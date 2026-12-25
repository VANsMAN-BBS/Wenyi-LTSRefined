"""Stage 6 R-02/R-16: idempotent usage ledger and unknown-usage call accounting."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from wenyi_core.llm.usage import (
    UsageSample,
    UsageTracker,
    empty_usage,
    make_usage_sample,
    validate_usage,
)
from wenyi_core.pipeline.run.runtime_usage import UsageCoordinator
from wenyi_core.storage.file import FileStorage
from wenyi_core.storage.sqlite import SqliteStorage


class UsageSource:
    def __init__(self, tracker: UsageTracker):
        self.tracker = tracker

    def usage_summary(self) -> dict:
        return self.tracker.summary()


def record(tracker: UsageTracker, *, total: int = 10) -> None:
    tracker.record(
        "cheap",
        UsageSample(prompt_tokens=total - 3, completion_tokens=3, total_tokens=total),
        "synthetic.stage",
    )


@pytest.fixture(params=["file", "sqlite"])
def store(request, tmp_path):
    storage = (
        FileStorage(str(tmp_path / "state"))
        if request.param == "file"
        else SqliteStorage(str(tmp_path / "state"))
    )
    yield storage
    if isinstance(storage, SqliteStorage):
        storage.close_all()
    else:
        storage.close()


def test_single_coordinator_normal_flush_and_repeated_flush(store):
    tracker = UsageTracker()
    coordinator = UsageCoordinator(UsageSource(tracker))
    record(tracker)
    first = coordinator.flush(store, scope="first")
    assert (first["totals"]["calls"], first["totals"]["total_tokens"]) == (1, 10)
    again = coordinator.flush(store, scope="repeat")
    assert (again["totals"]["calls"], again["totals"]["total_tokens"]) == (1, 10)
    assert store.load_usage()["totals"]["calls"] == 1
    assert [event["scope"] for event in store.list_events(event_type="usage_summary")] == ["first"]


def test_two_coordinators_sharing_tracker_sequential_flush_counts_once(store):
    tracker = UsageTracker()
    first = UsageCoordinator(UsageSource(tracker))
    second = UsageCoordinator(UsageSource(tracker))
    record(tracker)
    assert first.flush(store, scope="a")["totals"]["calls"] == 1
    record(tracker)
    result = second.flush(store, scope="b")
    assert (result["totals"]["calls"], result["totals"]["total_tokens"]) == (2, 20)
    assert (
        store.load_usage()["totals"]["calls"],
        store.load_usage()["totals"]["total_tokens"],
    ) == (
        2,
        20,
    )
    # Re-flushing either coordinator without new calls and with old coordinators must
    # not replay a historical increment.
    for coordinator in (first, second):
        retried = coordinator.flush(store, scope="retry")
        assert (retried["totals"]["calls"], retried["totals"]["total_tokens"]) == (2, 20)
    assert store.load_usage()["totals"]["calls"] == 2


def test_two_coordinators_sharing_tracker_concurrent_flush(store):
    tracker = UsageTracker()
    coordinators = [UsageCoordinator(UsageSource(tracker)), UsageCoordinator(UsageSource(tracker))]
    record(tracker)
    record(tracker)
    barrier = threading.Barrier(2, timeout=5)

    def flush(index: int) -> int:
        barrier.wait()
        return coordinators[index].flush(store, scope=f"thread-{index}")["totals"]["calls"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(flush, range(2)))
    assert results == [2, 2]
    assert (
        store.load_usage()["totals"]["calls"],
        store.load_usage()["totals"]["total_tokens"],
    ) == (
        2,
        20,
    )
    # Repeated recovery/flush after concurrency remains idempotent.
    for index, coordinator in enumerate(coordinators):
        assert coordinator.flush(store, scope=f"repeat-{index}")["totals"]["calls"] == 2
    assert store.load_usage()["totals"]["calls"] == 2


def test_flush_prepare_failure_keeps_unpersisted_calls_for_retry(store, monkeypatch):
    tracker = UsageTracker()
    coordinator = UsageCoordinator(UsageSource(tracker))
    record(tracker)
    monkeypatch.setattr(store, "prepare_usage_commit", Mock(side_effect=OSError("prepare failed")))
    with pytest.raises(OSError, match="prepare failed"):
        coordinator.flush(store, scope="first")
    assert store.load_usage() is None

    monkeypatch.undo()
    record(tracker)
    assert coordinator.flush(store, scope="retry")["totals"]["calls"] == 2
    assert store.load_usage()["totals"]["calls"] == 2
    assert store.load_usage()["totals"]["total_tokens"] == 20


def test_commit_success_but_confirmation_lost_is_recovered_once(store, monkeypatch):
    tracker = UsageTracker()
    coordinator = UsageCoordinator(UsageSource(tracker))
    record(tracker)
    original_recover = store.recover_usage
    calls = 0

    def fail_after_publish():
        nonlocal calls
        calls += 1
        original_recover()
        if calls == 2:
            raise OSError("confirmation lost")

    monkeypatch.setattr(store, "recover_usage", fail_after_publish)
    with pytest.raises(OSError, match="confirmation lost"):
        coordinator.flush(store, scope="first")
    monkeypatch.undo()

    # Recovery publishes the journaled snapshot; retrying the same flush is idempotent.
    store.recover_usage()
    store.recover_usage()
    assert store.load_usage()["totals"]["calls"] == 1
    assert coordinator.flush(store, scope="retry")["totals"]["calls"] == 1
    assert store.load_usage()["totals"]["calls"] == 1

    record(tracker)
    assert coordinator.flush(store, scope="new-call")["totals"]["calls"] == 2
    assert store.load_usage()["totals"]["calls"] == 2


def test_pending_journal_survives_simulated_process_restart(store, monkeypatch):
    tracker = UsageTracker()
    first = UsageCoordinator(UsageSource(tracker))
    record(tracker)
    original_recover = store.recover_usage
    calls = 0

    def fail_second_recover():
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("crash before publish")
        original_recover()

    monkeypatch.setattr(store, "recover_usage", fail_second_recover)
    with pytest.raises(OSError, match="crash before publish"):
        first.flush(store, scope="first")
    monkeypatch.undo()
    assert store.read_artifact("usage-pending.json") is not None

    # A new process creates a new tracker; the journaled older snapshot is published
    # first and the new call is added once.
    new_tracker = UsageTracker()
    restarted = UsageCoordinator(UsageSource(new_tracker))
    record(new_tracker)
    result = restarted.flush(store, scope="restart")
    assert (result["totals"]["calls"], result["totals"]["total_tokens"]) == (2, 20)
    assert store.read_artifact("usage-pending.json") is None
    assert restarted.flush(store, scope="restart-repeat")["totals"]["calls"] == 2
    assert store.load_usage()["totals"]["calls"] == 2


def test_same_tracker_new_coordinator_ignores_calls_from_before_its_start(store):
    tracker = UsageTracker()
    record(tracker)
    coordinator = UsageCoordinator(UsageSource(tracker))
    assert coordinator.flush(store, scope="initial")["totals"]["calls"] == 0
    assert store.load_usage() is None
    record(tracker)
    assert coordinator.flush(store, scope="new")["totals"]["calls"] == 1


def test_old_usage_ledger_without_new_fields_stays_compatible():
    base = empty_usage()
    old_fields = [
        key
        for key in base["totals"]
        if key not in {"usage_unknown_calls", "usage_partial_calls", "cache_hit_rate"}
    ]
    slot = {key: 2 if key == "calls" else 0 for key in old_fields}
    old = {
        "schema_version": 3,
        "totals": dict(slot),
        "by_tier": {"cheap": dict(slot)},
        "by_stage": {"synthetic.stage": dict(slot)},
        "by_provider": {"unknown": dict(slot)},
        "by_model": {"unknown": dict(slot)},
        "labels": {},
    }
    migrated = validate_usage(old)
    assert migrated["totals"]["calls"] == 2
    assert migrated["totals"]["usage_unknown_calls"] == 0
    assert migrated["totals"]["usage_partial_calls"] == 0
    assert "source_snapshots" not in migrated


@pytest.mark.parametrize("backend", ["file", "sqlite"])
def test_file_and_sqlite_report_same_usage_totals(tmp_path, backend):
    store = (
        FileStorage(str(tmp_path / "file"))
        if backend == "file"
        else SqliteStorage(str(tmp_path / "sqlite"))
    )
    try:
        tracker = UsageTracker()
        coordinator = UsageCoordinator(UsageSource(tracker))
        record(tracker)
        tracker.record("cheap", None, "synthetic.stage")
        result = coordinator.flush(store, scope="same")
        assert result["totals"]["calls"] == 2
        assert result["totals"]["total_tokens"] == 10
        assert result["totals"]["usage_unknown_calls"] == 1
        assert store.load_usage()["totals"] == result["totals"]
    finally:
        if isinstance(store, SqliteStorage):
            store.close_all()
        else:
            store.close()


def test_r16_none_usage_counts_call_without_inventing_tokens():
    tracker = UsageTracker()
    tracker.record("strong", None, "synthetic.failure", provider="p", model="m")
    totals = tracker.summary()["totals"]
    assert totals["calls"] == 1
    assert totals["usage_unknown_calls"] == 1
    assert totals["usage_partial_calls"] == 0
    assert totals["prompt_tokens"] == 0
    assert totals["completion_tokens"] == 0
    assert totals["total_tokens"] == 0
    slot = tracker.summary()["by_stage"]["synthetic.failure"]
    assert slot["calls"] == 1
    assert slot["usage_unknown_calls"] == 1
    assert slot["total_tokens"] == 0


def test_r16_partial_usage_keeps_known_tokens_and_marks_partial():
    sample = make_usage_sample(SimpleNamespace(prompt_tokens=40, completion_tokens=10))
    assert sample is not None
    assert sample.partial is True
    assert (sample.prompt_tokens, sample.completion_tokens, sample.total_tokens) == (40, 10, 50)
    tracker = UsageTracker()
    tracker.record("cheap", sample, "synthetic.partial")
    totals = tracker.summary()["totals"]
    assert totals["calls"] == 1
    assert totals["usage_partial_calls"] == 1
    assert totals["usage_unknown_calls"] == 0
    assert totals["total_tokens"] == 50


def test_r16_abnormal_or_missing_provider_usage_is_unknown_not_zero():
    from wenyi_core.llm.providers._openai_compatible import normalize_openai_usage
    from wenyi_core.llm.providers.deepseek import normalize_deepseek_usage
    from wenyi_core.llm.providers.gemini import extract_gemini_usage

    abnormal = SimpleNamespace(prompt_tokens="bad", completion_tokens=-1, total_tokens=None)
    assert make_usage_sample(abnormal) is None
    assert normalize_openai_usage(None) is None
    assert normalize_openai_usage(SimpleNamespace(prompt_tokens="bad")) is None
    assert normalize_deepseek_usage(SimpleNamespace()) is None
    assert extract_gemini_usage(None) is None
    tracker = UsageTracker()
    tracker.record("cheap", make_usage_sample(abnormal), "synthetic.abnormal")
    totals = tracker.summary()["totals"]
    assert totals["calls"] == 1
    assert totals["usage_unknown_calls"] == 1
    assert totals["total_tokens"] == 0
