"""Stage 5 R-01/R-02/R-16 findings, flipped by Stage 6 reliability remediation.

Stage 5 originally pinned the defective behaviour so the audit had executable
evidence. Stage 6 fixes those defects; these assertions now require strict glossary
failures, no false checkpoints, one ledger count per provider call and explicit
unknown-usage call counting.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from wenyi_core.glossary.store import GlossaryStore
from wenyi_core.llm.json_parser import JsonParseError
from wenyi_core.llm.retrying import EmptyResponseError, ProviderRequestError
from wenyi_core.llm.usage import UsageSample, UsageTracker
from wenyi_core.models.document import Segment
from wenyi_core.pipeline.run.runtime_usage import UsageCoordinator
from wenyi_core.pipeline.translate.translation import TranslationService
from wenyi_core.steps.agents.glossary_extractor import (
    GlossaryExtractionError,
    GlossaryExtractor,
)
from wenyi_core.storage.file import FileStorage
from wenyi_core.storage.sqlite import SqliteStorage

from tests.pipeline_fixtures import fake_agent_config
from tests.stage5.fake_provider import ScriptedFakeClient

ZERO_SUMMARY = {
    "inserted": 0,
    "conflict": 0,
    "unchanged": 0,
    "history_matched": 0,
    "history_aligned": 0,
    "history_unresolved": 0,
}
FAILURE_SCENARIOS = (
    "rate_limit_429",
    "server_error_5xx",
    "timeout",
    "connection_drop",
    "response_lost",
    "empty_response",
    "invalid_json",
)


def _normal_terms_response(messages, operation, json_mode):
    return json.dumps(
        {
            "terms": [
                {
                    "source": "Alpha",
                    "target": "阿尔法",
                    "type": "person",
                }
            ]
        },
        ensure_ascii=False,
    )


class _UsageSource:
    def __init__(self, tracker: UsageTracker):
        self.tracker = tracker

    def usage_summary(self) -> dict:
        return self.tracker.summary()


def _record_call(tracker: UsageTracker) -> None:
    tracker.record(
        "cheap",
        UsageSample(prompt_tokens=7, completion_tokens=3, total_tokens=10),
        "synthetic.stage",
    )


@pytest.mark.parametrize("scenario", FAILURE_SCENARIOS)
def test_r01_extractor_failure_raises_instead_of_empty_terms(scenario):
    """Stage 6 R-01: provider/parse failures propagate and are not absorbed as []."""
    client = ScriptedFakeClient([scenario], normal_response=_normal_terms_response)
    extractor = GlossaryExtractor(client, fake_agent_config())
    with pytest.raises(
        (ProviderRequestError, EmptyResponseError, JsonParseError, GlossaryExtractionError)
    ):
        extractor.extract("Alpha arrives.", "阿尔法到达。", [])
    assert len(client.calls) == 1
    assert client.attempts[0]["scenario"] == scenario
    assert client.attempts[0]["request_sent"] is True
    assert client.sent_calls == 1


def test_r01_control_normal_response_extracts_term():
    client = ScriptedFakeClient(["normal"], normal_response=_normal_terms_response)
    extractor = GlossaryExtractor(client, fake_agent_config())
    terms = extractor.extract("Alpha arrives.", "阿尔法到达。", [])
    assert [(term.source, term.target, term.type) for term in terms] == [
        ("Alpha", "阿尔法", "person")
    ]


def test_r01_failed_batch_extraction_does_not_log_completed_checkpoint(tmp_path):
    """Stage 6 R-01: a failed extraction neither logs completion nor advances the checkpoint."""
    glossary = GlossaryStore(str(tmp_path / "glossary.db"))
    store = FileStorage(str(tmp_path / "file_state"))
    try:
        client = ScriptedFakeClient(["rate_limit_429"])
        extractor = GlossaryExtractor(client, fake_agent_config())

        with pytest.raises(ProviderRequestError):
            extractor.extract_and_store(
                glossary,
                "Alpha arrives.",
                "阿尔法到达。",
                chapter=7,
                source_corpus="Alpha arrives.",
            )
        assert glossary.stats() == {"terms": 0, "open_conflicts": 0}

        client2 = ScriptedFakeClient(["rate_limit_429"])
        extractor2 = GlossaryExtractor(client2, fake_agent_config())
        service = object.__new__(TranslationService)
        service._runtime = SimpleNamespace(extractor=extractor2)
        with pytest.raises(ProviderRequestError):
            service.extract_batch_glossary(
                glossary,
                store,
                7,
                0,
                [Segment(index=0, source="Alpha arrives.", target="阿尔法到达。")],
                {},
                "Alpha arrives.",
            )
        assert store.list_events(event_type="batch_glossary_extracted") == []
        assert store.completed_batch_glossary_keys(7) == set()
        assert client2.sent_calls == 1
        assert client2.attempts[0]["reason"] == "rate_limited"
    finally:
        store.close()
        glossary.close()


@pytest.mark.parametrize("backend", ["file", "sqlite"])
def test_r02_two_coordinators_sharing_one_tracker_bill_each_call_once(tmp_path, backend):
    """Stage 6 R-02: shared tracker coordinators count each provider call exactly once."""
    store = (
        FileStorage(str(tmp_path / "state"))
        if backend == "file"
        else SqliteStorage(str(tmp_path / "state"))
    )
    try:
        tracker = UsageTracker()
        source = _UsageSource(tracker)
        first_coordinator = UsageCoordinator(source)
        second_coordinator = UsageCoordinator(source)

        _record_call(tracker)
        first = first_coordinator.flush(store, scope="a")["totals"]
        assert (first["calls"], first["prompt_tokens"], first["total_tokens"]) == (1, 7, 10)

        _record_call(tracker)
        second = second_coordinator.flush(store, scope="b")["totals"]
        ledger = store.load_usage()["totals"]
        assert (second["calls"], second["prompt_tokens"], second["total_tokens"]) == (2, 14, 20)
        assert (ledger["calls"], ledger["prompt_tokens"], ledger["total_tokens"]) == (2, 14, 20)

        retried = first_coordinator.flush(store, scope="a-final")["totals"]
        assert (retried["calls"], retried["prompt_tokens"], retried["total_tokens"]) == (2, 14, 20)
        assert tracker.summary()["totals"]["calls"] == 2
        assert [e["scope"] for e in store.list_events(event_type="usage_summary")] == ["a", "b"]
    finally:
        if isinstance(store, SqliteStorage):
            store.close_all()
        else:
            store.close()


def test_r16_missing_usage_sample_counts_call_with_unknown_tokens():
    """Stage 6 R-16: missing usage still counts the call without inventing tokens."""
    tracker = UsageTracker()
    tracker.record("cheap", None, "synthetic.failure")
    tracker.record(
        "cheap",
        UsageSample(
            prompt_tokens=5,
            completion_tokens=2,
            total_tokens=7,
            cache_hit_tokens=0,
        ),
        "synthetic.success",
    )
    summary = tracker.summary()
    assert summary["totals"]["calls"] == 2
    assert summary["totals"]["total_tokens"] == 7
    assert summary["totals"]["usage_unknown_calls"] == 1
    failure_slot = summary["by_stage"]["synthetic.failure"]
    assert failure_slot["calls"] == 1
    assert failure_slot["usage_unknown_calls"] == 1
    assert failure_slot["total_tokens"] == 0
    assert summary["by_stage"]["synthetic.success"]["calls"] == 1
    assert summary["by_stage"]["synthetic.success"]["usage_unknown_calls"] == 0
