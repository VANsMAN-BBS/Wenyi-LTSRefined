"""Stage 5 infrastructure tests: synthetic data, scripted providers, faults, integrity."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import replace
from pathlib import Path

import pytest
from wenyi_core.llm.retrying import ProviderRequestError
from wenyi_core.models.document import Chapter

from tests.stage5 import faults
from tests.stage5.fake_provider import (
    INVALID_JSON_TEXT,
    SCENARIOS,
    ScriptedFakeClient,
    run_provider_script,
)
from tests.stage5.faults import FaultInjector, intercept
from tests.stage5.integrity import (
    check_state_integrity,
    compare_snapshots,
    full_integrity_report,
    snapshot_storage,
    verify_original_manifest,
)
from tests.stage5.synthetic import (
    PROFILES,
    SyntheticParams,
    close_storage,
    generate_project,
    make_storage,
)

TINY = SyntheticParams(
    name="tiny",
    chapters=3,
    segments_per_chapter=6,
    seed=11,
    term_count=4,
    conflict_count=2,
    resolved_conflicts=0,
    events_per_chapter=2,
    review_runs=1,
    review_artifacts_per_run=1,
)


def _generate_tiny(tmp_path: Path, backend: str) -> dict:
    return generate_project(TINY, tmp_path / f"gen_{backend}", backend=backend)


# ── Synthetic generator ────────────────────────────────────────────────────


def test_synthetic_params_validation_and_profile_scales():
    assert set(PROFILES) == {"small", "medium", "large"}
    assert PROFILES["small"].total_segments == 1_000
    assert PROFILES["medium"].total_segments == 30_000
    assert PROFILES["large"].total_segments == 25_000
    for kwargs in (
        {"term_count": 1, "conflict_count": 2},
        {"events_per_chapter": 0},
        {"name": "bad name"},
    ):
        params = dict(name="valid", chapters=1, segments_per_chapter=1)
        params.update(kwargs)
        with pytest.raises(ValueError):
            SyntheticParams(**params)


@pytest.mark.parametrize("backend", ["file", "sqlite"])
def test_synthetic_generation_is_complete_and_integrity_clean(tmp_path, backend):
    report = _generate_tiny(tmp_path, backend)
    assert report["generator_version"].startswith("stage5-synthetic-")
    assert report["backend"] == backend
    assert report["counts"] == {
        "chapters": 3,
        "segments": 18,
        "segments_with_target": 18,
        "terms_inserted": 4,
        "conflicts": 2,
        "resolved_conflicts": 0,
        "open_conflicts": 2,
        "events": 8,
        "review_runs": 1,
        "review_artifacts": 3,
        "usage_calls": 3,
        "usage_total_tokens": 45,
    }
    assert len(report["source_sha256"]) == 64
    assert len(report["content_sha256"]) == 64
    assert report["timings_ms"]["total_ms"] > 0
    assert report["footprint"]["bytes"] > 0
    assert report["integrity"]["findings"] == []
    assert report["integrity"]["summary"]["clean"] is True
    json.dumps(report, ensure_ascii=False)

    store = make_storage(backend, report["state_dir"], create=False)
    try:
        manifest = store.load_manifest()
        assert manifest["initialized"] is True
        assert manifest["title"] == "Synthetic Book tiny seed=11"
        assert manifest["source_sha256"] == report["source_sha256"]
        assert [entry["status"] for entry in manifest["chapters"]] == ["done"] * 3
        assert store.pending_chapters() == []
        chapter = store.load_chapter(0)
        assert len(chapter.segments) == 6
        assert chapter.segments[0].source.startswith("S000P0000 ")
        assert chapter.segments[0].target.startswith("T000P0000 ")
        assert store.stats() == {"terms": 4, "open_conflicts": 2}
        assert store.completed_batch_glossary_keys(0) == {"0:6"}
        assert store.load_latest_review_result()["review_id"] == "review-synthetic-001"
        assert store.load_usage()["totals"]["calls"] == 3
    finally:
        close_storage(store, backend)


def test_synthetic_content_is_reproducible_across_backends_and_seed(tmp_path):
    params = replace(TINY, name="repro")
    file_report = generate_project(params, tmp_path / "file", backend="file")
    sqlite_report = generate_project(params, tmp_path / "sqlite", backend="sqlite")
    assert file_report["content_sha256"] == sqlite_report["content_sha256"]
    assert file_report["source_sha256"] == sqlite_report["source_sha256"]
    assert file_report["counts"] == sqlite_report["counts"]

    repeat = generate_project(params, tmp_path / "repeat", backend="sqlite")
    assert repeat["content_sha256"] == sqlite_report["content_sha256"]
    assert repeat["source_sha256"] == sqlite_report["source_sha256"]

    changed = generate_project(replace(params, seed=12), tmp_path / "changed", backend="sqlite")
    assert changed["content_sha256"] != sqlite_report["content_sha256"]


def test_generator_refuses_non_empty_target_directory(tmp_path):
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "existing.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(FileExistsError):
        generate_project(TINY, occupied, backend="sqlite")
    assert (occupied / "existing.txt").read_text(encoding="utf-8") == "keep"


# ── Scripted fake provider ─────────────────────────────────────────────────

_MESSAGES = [
    {"role": "system", "content": "synthetic system prompt"},
    {"role": "user", "content": "synthetic user prompt"},
]
_CLIENT_ERRORS = {
    "timeout",
    "connection_drop",
    "rate_limit_429",
    "server_error_5xx",
    "response_lost",
    "truncated_response",
}


def test_scenario_catalog_covers_required_cases():
    assert set(SCENARIOS) == {
        "normal",
        "delay",
        "timeout",
        "connection_drop",
        "empty_response",
        "truncated_response",
        "invalid_json",
        "rate_limit_429",
        "server_error_5xx",
        "response_lost",
    }


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_scripted_fake_client_scenarios_record_attempts(scenario):
    client = ScriptedFakeClient([scenario], delay_seconds=0.01)
    if scenario in _CLIENT_ERRORS:
        with pytest.raises(ProviderRequestError) as raised:
            client.complete(_MESSAGES, operation="glossary.extract", json_mode=True)
        if scenario == "rate_limit_429":
            assert raised.value.status_code == 429
            assert raised.value.reason == "rate_limited"
        elif scenario == "server_error_5xx":
            assert raised.value.status_code == 503
        elif scenario == "timeout":
            assert raised.value.reason == "timeout"
        elif scenario == "truncated_response":
            assert raised.value.reason is None
    else:
        value = client.complete(_MESSAGES, operation="glossary.extract", json_mode=True)
        if scenario == "empty_response":
            assert value == ""
        elif scenario == "invalid_json":
            assert value == INVALID_JSON_TEXT
        else:
            assert value == "[]"
    assert len(client.calls) == 1
    assert client.calls[0]["operation"] == "glossary.extract"
    assert client.sent_calls == 1
    assert len(client.attempts) == 1
    assert client.attempts[0]["scenario"] == scenario
    assert client.attempts[0]["request_sent"] is True
    expected_received = 0 if scenario in _CLIENT_ERRORS else 1
    assert client.received_responses == expected_received


def test_scripted_fake_client_advances_script_and_records_delay():
    client = ScriptedFakeClient(
        ["rate_limit_429", "normal", "delay"],
        normal_response="synthetic-answer",
        delay_seconds=0.03,
    )
    with pytest.raises(ProviderRequestError):
        client.complete(_MESSAGES, operation="glossary.extract", json_mode=False)
    assert client.complete(_MESSAGES, operation="glossary.extract", json_mode=False) == (
        "synthetic-answer"
    )
    started = time.perf_counter()
    assert client.complete(_MESSAGES, operation="glossary.extract", json_mode=False) == (
        "synthetic-answer"
    )
    elapsed = time.perf_counter() - started
    assert elapsed >= 0.025
    assert [attempt["scenario"] for attempt in client.attempts] == [
        "rate_limit_429",
        "normal",
        "delay",
    ]
    assert [attempt["outcome"] for attempt in client.attempts] == [
        "error",
        "response",
        "delayed_response",
    ]
    assert len(client.calls) == 3
    assert client.sent_calls == 3
    assert client.received_responses == 2
    assert client.last_attempt()["delay_seconds"] == 0.03


@pytest.mark.parametrize(
    ("scenario", "error_name"),
    [
        ("timeout", "ProviderRequestError"),
        ("connection_drop", "ProviderRequestError"),
        ("rate_limit_429", "ProviderRequestError"),
        ("server_error_5xx", "ProviderRequestError"),
        ("response_lost", "ProviderRequestError"),
        ("empty_response", "EmptyResponseError"),
        ("truncated_response", "TruncatedResponseError"),
    ],
)
def test_scripted_provider_single_attempt_failures(scenario, error_name):
    result = run_provider_script([scenario], max_retries=0)
    assert result["status"] == "error"
    assert result["exception"] == error_name
    assert result["sent_calls"] == 1
    assert result["received_responses"] == 0
    assert result["attempts"][0]["scenario"] == scenario
    assert result["attempts"][0]["request_sent"] is True


def test_scripted_provider_normal_invalid_json_and_delay():
    normal = run_provider_script(["normal"], max_retries=0)
    assert normal["status"] == "ok" and normal["value"] == "[]"
    assert (normal["sent_calls"], normal["received_responses"]) == (1, 1)

    invalid = run_provider_script(["invalid_json"], max_retries=0)
    assert invalid["status"] == "ok" and invalid["value"] == INVALID_JSON_TEXT
    assert invalid["received_responses"] == 1

    started = time.perf_counter()
    delayed = run_provider_script(["delay"], max_retries=0, delay_seconds=0.03)
    elapsed = time.perf_counter() - started
    assert delayed["status"] == "ok" and delayed["value"] == "[]"
    assert elapsed >= 0.025
    assert delayed["attempts"][0]["outcome"] == "delayed_response"


@pytest.mark.parametrize(
    "scenario",
    [
        "rate_limit_429",
        "server_error_5xx",
        "timeout",
        "connection_drop",
        "response_lost",
        "empty_response",
    ],
)
def test_scripted_provider_retries_transient_failures(scenario):
    result = run_provider_script([scenario, "normal"], max_retries=1)
    assert result["status"] == "ok"
    assert result["value"] == "[]"
    assert result["sent_calls"] == 2
    assert result["received_responses"] == 1
    assert [attempt["outcome"] for attempt in result["attempts"]] == ["error", "response"]
    assert len(result["log"]["sleeps"]) == 1
    events = [event["event"] for event in result["log"]["events"]]
    assert events == ["llm_retry_wait"]


def test_scripted_provider_keeps_truncated_nonretryable_and_reports_exhaustion():
    truncated = run_provider_script(["truncated_response", "normal"], max_retries=2)
    assert truncated["status"] == "error"
    assert truncated["exception"] == "TruncatedResponseError"
    assert truncated["sent_calls"] == 1
    assert truncated["log"]["sleeps"] == []

    exhausted = run_provider_script(["rate_limit_429", "rate_limit_429"], max_retries=1)
    assert exhausted["status"] == "error"
    assert exhausted["exception"] == "ProviderRequestError"
    assert exhausted["sent_calls"] == 2
    assert exhausted["received_responses"] == 0
    assert len(exhausted["log"]["sleeps"]) == 1
    events = [event["event"] for event in exhausted["log"]["events"]]
    assert events.count("llm_retry_wait") == 1
    assert "llm_retry_exhausted" in events


# ── Fault injection ────────────────────────────────────────────────────────


def test_fault_injector_is_off_by_default():
    injector = FaultInjector()
    assert injector.enabled is False
    assert faults.DEFAULT.enabled is False
    injector.add(faults.PROVIDER_BEFORE, exception=OSError("must-not-fire"))
    assert injector.trigger(faults.PROVIDER_BEFORE, op="x") is None
    assert injector.events == []
    assert injector.counts == {}
    with injector.guard(faults.EXPORT_RENDER, faults.EXPORT_PUBLISH, export_id=1):
        pass
    assert injector.events == []


def test_fault_injector_requires_pytest_process(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    with pytest.raises(RuntimeError, match="pytest"):
        FaultInjector(enabled=True)
    injector = FaultInjector()
    with pytest.raises(RuntimeError, match="pytest"):
        injector.enable()
    assert injector.enabled is False


def test_fault_injector_rules_recording_and_guards():
    with FaultInjector() as injector:
        injector.add(
            faults.PROVIDER_BEFORE,
            exception=OSError("second-call"),
            at_call=2,
            label="second",
        )
        assert injector.trigger(faults.PROVIDER_BEFORE, op="first") is None
        with pytest.raises(OSError, match="second-call"):
            injector.trigger(faults.PROVIDER_BEFORE, op="second")
        assert injector.trigger(faults.PROVIDER_BEFORE, op="third") is None
        assert [event["point"] for event in injector.events] == [faults.PROVIDER_BEFORE] * 3
        assert [event["fired"] for event in injector.events] == [False, True, False]
        assert injector.fired(faults.PROVIDER_BEFORE)[0]["label"] == "second"

        injector.add(
            faults.EXPORT_RENDER,
            action="callback",
            exception=lambda payload: payload["value"] + 1,
            at_call=1,
        )
        assert injector.trigger(faults.EXPORT_RENDER, value=41) == 42

        body_ran: list[int] = []
        injector.add(faults.PROVIDER_AFTER, exception=RuntimeError("after-body"), at_call=1)
        with pytest.raises(RuntimeError, match="after-body"):
            with injector.guard(faults.PROVIDER_BEFORE, faults.PROVIDER_AFTER, tag="g"):
                body_ran.append(1)
        assert body_ran == [1]

        injector.add(faults.RESULT_PARSE, exception=ValueError("before-body"), at_call=1)
        with pytest.raises(ValueError, match="before-body"):
            with injector.guard(faults.RESULT_PARSE, faults.RESULT_PARSE):
                body_ran.append(2)
        assert body_ran == [1]
        assert injector.points().count(faults.EXPORT_RENDER) == 1
    assert injector.enabled is False


@pytest.mark.parametrize("backend", ["file", "sqlite"])
def test_fault_intercept_save_commit_and_provider_lifecycle(tmp_path, monkeypatch, backend):
    report = _generate_tiny(tmp_path, backend)
    store = make_storage(backend, report["state_dir"], create=False)
    try:
        with FaultInjector() as injector:
            intercept(
                monkeypatch,
                injector,
                store,
                "write_artifact",
                before=faults.SAVE_BEFORE,
                after=faults.SAVE_AFTER,
                payload_factory=lambda key, value: {"op": "write_artifact", "key": key},
            )
            injector.add(
                faults.SAVE_BEFORE, exception=OSError("save-before"), at_call=1, label="save1"
            )
            with pytest.raises(OSError, match="save-before"):
                store.write_artifact("custom/fault.json", {"v": 1})
            assert store.read_artifact("custom/fault.json") is None

            injector.add(
                faults.SAVE_AFTER, exception=OSError("save-after"), at_call=1, label="save2"
            )
            with pytest.raises(OSError, match="save-after"):
                store.write_artifact("custom/fault.json", {"v": 2})
            assert store.read_artifact("custom/fault.json") == {"v": 2}

            intercept(
                monkeypatch,
                injector,
                store,
                "save_chapter_with_status",
                before=faults.COMMIT_BEFORE,
                after=faults.COMMIT_AFTER,
                payload_factory=lambda chapter, status: {
                    "op": "save_chapter_with_status",
                    "chapter": chapter.index,
                    "status": status,
                },
            )
            injector.add(faults.COMMIT_AFTER, exception=OSError("ack-lost"), at_call=1, label="ack")
            chapter = store.load_chapter(0)
            chapter.segments[0].target = "commit-target"
            with pytest.raises(OSError, match="ack-lost"):
                store.save_chapter_with_status(chapter, "done")
            assert store.load_chapter(0).segments[0].target == "commit-target"
            assert store.load_manifest()["chapters"][0]["status"] == "done"
            # Retry after the simulated lost acknowledgement is idempotent.
            store.save_chapter_with_status(chapter, "done")
            assert store.load_chapter(0).segments[0].target == "commit-target"

            client = ScriptedFakeClient(["normal", "normal"])
            intercept(
                monkeypatch,
                injector,
                client,
                "complete",
                before=faults.PROVIDER_BEFORE,
                after=faults.PROVIDER_AFTER,
                payload_factory=lambda *args, **kwargs: {"op": kwargs.get("operation")},
            )
            injector.add(
                faults.PROVIDER_AFTER,
                exception=OSError("provider-ack-lost"),
                at_call=1,
                label="provider",
            )
            with pytest.raises(OSError, match="provider-ack-lost"):
                client.complete(_MESSAGES, operation="glossary.extract", json_mode=True)
            assert len(client.calls) == 1
            assert client.received_responses == 1
            assert client.complete(_MESSAGES, operation="glossary.extract", json_mode=True) == "[]"

            export_target = tmp_path / "export_out" / "synthetic.txt"
            injector.add(faults.EXPORT_RENDER, exception=OSError("render-before"), at_call=1)
            with pytest.raises(OSError, match="render-before"):
                with injector.guard(faults.EXPORT_RENDER, faults.EXPORT_PUBLISH, export_id=1):
                    export_target.parent.mkdir(parents=True, exist_ok=True)
                    export_target.write_text("complete", encoding="utf-8")
            assert not export_target.exists()

            injector.add(faults.EXPORT_PUBLISH, exception=OSError("publish-ack-lost"), at_call=1)
            with pytest.raises(OSError, match="publish-ack-lost"):
                with injector.guard(faults.EXPORT_RENDER, faults.EXPORT_PUBLISH, export_id=1):
                    export_target.parent.mkdir(parents=True, exist_ok=True)
                    export_target.write_text("complete", encoding="utf-8")
            assert export_target.read_text(encoding="utf-8") == "complete"

            fired = {(event["point"], event["label"]) for event in injector.fired()}
            assert (faults.SAVE_BEFORE, "save1") in fired
            assert (faults.SAVE_AFTER, "save2") in fired
            assert (faults.COMMIT_AFTER, "ack") in fired
            assert (faults.PROVIDER_AFTER, "provider") in fired
    finally:
        close_storage(store, backend)


# ── Integrity tool ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("backend", ["file", "sqlite"])
def test_integrity_clean_state_has_no_findings(tmp_path, backend):
    report = _generate_tiny(tmp_path, backend)
    store = make_storage(backend, report["state_dir"], create=False)
    try:
        full = full_integrity_report(store)
        assert full["findings"] == []
        assert full["summary"]["clean"] is True
        snapshot = full["snapshot"]
        assert snapshot["backend"] == backend
        assert snapshot["exists"] is True
        assert snapshot["manifest"]["present"] is True
        assert snapshot["manifest"]["chapter_count"] == 3
        assert set(snapshot["chapters"]) == {"0", "1", "2"}
        assert snapshot["glossary"]["stats"] == {"terms": 4, "open_conflicts": 2}
        assert len(snapshot["glossary"]["terms"]) == 4
        assert snapshot["usage"]["calls"] == 3
        assert snapshot["events"]["count"] == 8
        assert snapshot["pending"] == {"usage_pending": False, "initializing": False}
        assert snapshot["reviews"]["latest_review_id"] == "review-synthetic-001"
        assert snapshot["read_side_effects"] == {}
        fingerprint = full["fingerprint"]
        assert fingerprint["backend"] == backend
        if backend == "sqlite":
            database = fingerprint["database"]
            assert database["quick_check"] == "ok"
            assert database["tables"]["glossary"] == 4
            assert database["tables"]["artifacts"] >= 3
        else:
            paths = {entry["path"] for entry in fingerprint["files"]}
            assert {"manifest.json", "usage.json", "events.jsonl"} <= paths
    finally:
        close_storage(store, backend)


@pytest.mark.parametrize("backend", ["file", "sqlite"])
def test_integrity_detects_missing_chapter(tmp_path, backend):
    report = _generate_tiny(tmp_path, backend)
    store = make_storage(backend, report["state_dir"], create=False)
    try:
        before = snapshot_storage(store)
        if backend == "file":
            (Path(store.run_dir) / "chapters" / "ch1.json").unlink()
        else:
            store.delete_artifact("chapters/ch1.json")
        after = snapshot_storage(store)
        findings = check_state_integrity(store, snapshot=after)
        assert any(
            finding["category"] == "missing"
            and finding["code"] == "chapter_missing"
            and finding["scope"] == "chapters/ch1.json"
            for finding in findings
        ), findings
        comparison = compare_snapshots(before, after)
        assert any(item["scope"] == "chapters.1" for item in comparison["diff"]["missing"]), (
            comparison["diff"]
        )
        assert comparison["summary"]["by_category"]["missing"] >= 1
    finally:
        close_storage(store, backend)


@pytest.mark.parametrize("backend", ["file", "sqlite"])
def test_integrity_detects_uncommitted_markers_and_orphan_chapter(tmp_path, backend):
    report = _generate_tiny(tmp_path, backend)
    store = make_storage(backend, report["state_dir"], create=False)
    try:
        store.write_artifact("usage-pending.json", {"version": 1, "entries": []})
        findings = check_state_integrity(store)
        assert any(
            f["category"] == "uncommitted" and f["code"] == "usage_commit_pending" for f in findings
        ), findings
        store.delete_artifact("usage-pending.json")

        marker_key = ".initializing.json" if backend == "file" else "initializing.json"
        store.write_artifact(marker_key, {"source_sha256": "a" * 64})
        findings = check_state_integrity(store)
        assert any(
            f["category"] == "uncommitted" and f["code"] == "initialization_pending"
            for f in findings
        ), findings
        store.delete_artifact(marker_key)

        orphan = Chapter(index=9, title="Orphan", segments=[])
        if backend == "file":
            path = Path(store.run_dir) / "chapters" / "ch9.json"
            path.write_text(json.dumps(orphan.model_dump(), ensure_ascii=False), encoding="utf-8")
        else:
            store.write_artifact("chapters/ch9.json", orphan.model_dump())
        findings = check_state_integrity(store)
        assert any(
            f["category"] == "uncommitted"
            and f["code"] == "orphan_chapter_artifact"
            and f["scope"] == "chapters/ch9.json"
            for f in findings
        ), findings
    finally:
        close_storage(store, backend)


@pytest.mark.parametrize("backend", ["file", "sqlite"])
def test_integrity_detects_inconsistent_manifest(tmp_path, backend):
    report = _generate_tiny(tmp_path, backend)
    store = make_storage(backend, report["state_dir"], create=False)
    try:
        manifest = store.load_manifest()
        manifest["chapters"][1]["index"] = manifest["chapters"][0]["index"]
        store.save_manifest(manifest)
        findings = check_state_integrity(store)
        assert any(
            f["category"] == "inconsistent"
            and f["code"] == "manifest_duplicate_chapter_index"
            and f["scope"] == "manifest.chapters[1]"
            for f in findings
        ), findings
    finally:
        close_storage(store, backend)


@pytest.mark.parametrize("backend", ["file", "sqlite"])
def test_integrity_detects_tool_caused_side_effect(tmp_path, backend):
    report = _generate_tiny(tmp_path, backend)
    store = make_storage(backend, report["state_dir"], create=False)
    try:
        original_all_terms = store.all_terms
        stray = Path(store.run_dir) / "tool-side-effect.tmp"

        def touching_all_terms():
            stray.write_text("inspection artifact", encoding="utf-8")
            return original_all_terms()

        store.all_terms = touching_all_terms
        full = full_integrity_report(store)
        assert any(
            finding["category"] == "tool_caused" and finding["code"] == "snapshot_read_side_effect"
            for finding in full["findings"]
        ), full["findings"]
        assert "tool-side-effect.tmp" in full["snapshot"]["read_side_effects"]["added"]
        assert full["summary"]["by_category"]["tool_caused"] == 1
    finally:
        close_storage(store, backend)


def test_integrity_compare_classifies_missing_added_and_pending_changes(tmp_path):
    report = _generate_tiny(tmp_path, "sqlite")
    store = make_storage("sqlite", report["state_dir"], create=False)
    try:
        store.write_artifact("custom/data.json", {"v": 1})
        before = snapshot_storage(store)
        store.delete_artifact("custom/data.json")
        store.write_artifact("custom/added.json", {"v": 2})
        store.write_artifact("usage-pending.json", {"version": 1, "entries": []})
        after = snapshot_storage(store)
        comparison = compare_snapshots(before, after)
        scopes = {item["scope"] for item in comparison["diff"]["missing"]}
        assert "artifacts.custom/data.json" in scopes
        added = {item["scope"] for item in comparison["diff"]["added"]}
        assert "artifacts.custom/added.json" in added
        pending = {item["scope"] for item in comparison["diff"]["pending"]}
        assert "pending.usage_pending" in pending
        categories = comparison["summary"]["by_category"]
        assert categories["missing"] >= 1
        assert categories["uncommitted"] >= 2
    finally:
        close_storage(store, "sqlite")


def test_verify_manifest_detects_tampering_without_writing(tmp_path):
    root = tmp_path / "tree"
    (root / "sub").mkdir(parents=True)
    (root / "a.txt").write_text("alpha", encoding="utf-8")
    (root / "sub" / "b.txt").write_text("beta", encoding="utf-8")
    entries = []
    total = 0
    for relative in ("a.txt", "sub/b.txt"):
        data = (root / relative).read_bytes()
        total += len(data)
        entries.append(
            {
                "rel": relative,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"total_bytes": total, "files": entries}), encoding="utf-8")
    clean = verify_original_manifest(root, manifest_path)
    assert clean["unchanged"] is True
    assert clean["matched_files"] == 2
    assert clean["extra_files"] == []

    (root / "a.txt").write_text("ALPHA", encoding="utf-8")
    tampered = verify_original_manifest(root, manifest_path)
    assert tampered["unchanged"] is False
    assert tampered["hash_mismatch"] == ["a.txt"]
    assert tampered["matched_files"] == 1

    (root / "extra.txt").write_text("extra", encoding="utf-8")
    (root / "sub" / "b.txt").unlink()
    extra = verify_original_manifest(root, manifest_path)
    assert extra["missing"] == ["sub/b.txt"]
    assert extra["extra_files"] == ["extra.txt"]
    assert extra["unchanged"] is False
