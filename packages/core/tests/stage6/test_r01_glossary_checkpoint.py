"""Stage 6 R-01: strict glossary extraction and safe checkpoint ordering."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from wenyi_core.glossary.store import GlossaryStore
from wenyi_core.llm.json_parser import JsonParseError
from wenyi_core.llm.providers.fake import FakeClient
from wenyi_core.llm.retrying import ProviderRequestError
from wenyi_core.models.document import Chapter, Segment
from wenyi_core.pipeline.orchestrator import Orchestrator
from wenyi_core.pipeline.translate.translation import TranslationService
from wenyi_core.steps.agents.glossary_extractor import (
    GlossaryExtractionError,
    GlossaryExtractor,
)
from wenyi_core.storage.file import FileStorage

from tests.fake_llm import routing_handler
from tests.pipeline_fixtures import fake_agent_config, fake_pipeline_config
from tests.stage5.fake_provider import ScriptedFakeClient

FAILURE_SCENARIOS = (
    "rate_limit_429",
    "server_error_5xx",
    "timeout",
    "connection_drop",
    "response_lost",
    "empty_response",
    "invalid_json",
)


def _terms_response(*, terms: list[dict] | None = None) -> str:
    return json.dumps({"terms": [] if terms is None else terms}, ensure_ascii=False)


def _service(extractor: GlossaryExtractor) -> TranslationService:
    service = object.__new__(TranslationService)
    service._runtime = SimpleNamespace(extractor=extractor)
    return service


def _batch() -> list[Segment]:
    return [Segment(index=0, source="Alpha arrives.", target="阿尔法到达。")]


@pytest.mark.parametrize("scenario", FAILURE_SCENARIOS)
def test_r01_extract_failure_propagates_and_does_not_checkpoint(scenario, tmp_path):
    client = ScriptedFakeClient([scenario], normal_response=_terms_response)
    extractor = GlossaryExtractor(client, fake_agent_config())
    glossary = GlossaryStore(str(tmp_path / "glossary.db"))
    store = FileStorage(str(tmp_path / "state"))
    try:
        with pytest.raises((ProviderRequestError, JsonParseError, GlossaryExtractionError)):
            extractor.extract("Alpha arrives.", "阿尔法到达。", [])
        assert client.sent_calls == 1

        client2 = ScriptedFakeClient([scenario], normal_response=_terms_response)
        service2 = _service(GlossaryExtractor(client2, fake_agent_config()))
        with pytest.raises((ProviderRequestError, JsonParseError, GlossaryExtractionError)):
            service2.extract_batch_glossary(glossary, store, 0, 0, _batch(), {}, "Alpha arrives.")
        assert glossary.stats() == {"terms": 0, "open_conflicts": 0}
        assert store.list_events(event_type="batch_glossary_extracted") == []
        assert store.completed_batch_glossary_keys(0) == set()
    finally:
        store.close()
        glossary.close()


@pytest.mark.parametrize("response", ["[]", '{"terms": []}', "{}"])
def test_r01_valid_empty_result_is_success_and_advances_checkpoint(response, tmp_path):
    client = FakeClient(handler=lambda *_: response)
    extractor = GlossaryExtractor(client, fake_agent_config())
    glossary = GlossaryStore(str(tmp_path / "glossary.db"))
    store = FileStorage(str(tmp_path / "state"))
    try:
        assert extractor.extract("Alpha arrives.", "阿尔法到达。", []) == []
        summary = _service(extractor).extract_batch_glossary(
            glossary, store, 0, 0, _batch(), {}, "Alpha arrives."
        )
        assert summary == {
            "inserted": 0,
            "conflict": 0,
            "unchanged": 0,
            "history_matched": 0,
            "history_aligned": 0,
            "history_unresolved": 0,
        }
        events = store.list_events(event_type="batch_glossary_extracted")
        assert len(events) == 1
        assert store.completed_batch_glossary_keys(0) == {"0:1"}
    finally:
        store.close()
        glossary.close()


def test_r01_valid_nonempty_result_persists_terms_before_checkpoint(tmp_path):
    response = _terms_response(terms=[{"source": "Alpha", "target": "阿尔法", "type": "person"}])
    client = FakeClient(handler=lambda *_: response)
    extractor = GlossaryExtractor(client, fake_agent_config())
    glossary = GlossaryStore(str(tmp_path / "glossary.db"))
    store = FileStorage(str(tmp_path / "state"))
    try:
        summary = _service(extractor).extract_batch_glossary(
            glossary, store, 0, 0, _batch(), {}, "Alpha arrives."
        )
        assert summary["inserted"] == 1
        assert [(t.source, t.target) for t in glossary.all_terms()] == [("Alpha", "阿尔法")]
        events = store.list_events(event_type="batch_glossary_extracted")
        assert len(events) == 1
        assert events[0]["summary"]["inserted"] == 1
        assert store.completed_batch_glossary_keys(0) == {"0:1"}
    finally:
        store.close()
        glossary.close()


@pytest.mark.parametrize(
    "response",
    [
        '{"terms": 3}',
        '{"terms": ["not-an-object"]}',
        '{"no_terms": []}',
        "3",
        '"terms"',
    ],
)
def test_r01_invalid_response_structure_is_explicit_failure(response):
    client = FakeClient(handler=lambda *_: response)
    extractor = GlossaryExtractor(client, fake_agent_config())
    with pytest.raises(GlossaryExtractionError) as caught:
        extractor.extract("source", "target", [])
    assert caught.value.code in {
        "glossary_extraction_invalid_response",
        "glossary_extraction_unconfirmed",
    }


def test_r01_structurally_ambiguous_repair_is_unconfirmed():
    # Missing both brackets requires synthesizing structure; the result must not
    # be accepted as a successful empty or partial extraction.
    malformed = '{"terms": [{"source": "Alpha", "target": "阿尔法"'
    client = FakeClient(handler=lambda *_: malformed)
    extractor = GlossaryExtractor(client, fake_agent_config())
    with pytest.raises(GlossaryExtractionError) as caught:
        extractor.extract("source", "target", [])
    assert caught.value.code == "glossary_extraction_unconfirmed"


def test_r01_glossary_persist_failure_does_not_checkpoint_and_retry_succeeds(tmp_path):
    response = _terms_response(terms=[{"source": "Alpha", "target": "阿尔法", "type": "person"}])
    client = FakeClient(handler=lambda *_: response)
    extractor = GlossaryExtractor(client, fake_agent_config())
    service = _service(extractor)
    glossary = GlossaryStore(str(tmp_path / "glossary.db"))
    store = FileStorage(str(tmp_path / "state"))
    original_upsert = glossary.upsert_term
    try:
        glossary.upsert_term = Mock(side_effect=OSError("glossary write failed"))
        with pytest.raises(OSError, match="glossary write failed"):
            service.extract_batch_glossary(glossary, store, 0, 0, _batch(), {}, "Alpha arrives.")
        assert glossary.upsert_term.call_count == 1
        assert store.list_events(event_type="batch_glossary_extracted") == []
        assert store.completed_batch_glossary_keys(0) == set()

        glossary.upsert_term = original_upsert
        summary = service.extract_batch_glossary(
            glossary, store, 0, 0, _batch(), {}, "Alpha arrives."
        )
        assert summary["inserted"] == 1
        assert len(events := store.list_events(event_type="batch_glossary_extracted")) == 1
        assert events[0]["summary"]["inserted"] == 1
        assert store.completed_batch_glossary_keys(0) == {"0:1"}
        assert len(glossary.all_terms()) == 1
    finally:
        store.close()
        glossary.close()


def test_r01_checkpoint_failure_after_terms_persisted_retries_without_duplicates(tmp_path):
    response = _terms_response(terms=[{"source": "Alpha", "target": "阿尔法", "type": "person"}])
    client = FakeClient(handler=lambda *_: response)
    extractor = GlossaryExtractor(client, fake_agent_config())
    service = _service(extractor)
    glossary = GlossaryStore(str(tmp_path / "glossary.db"))
    store = FileStorage(str(tmp_path / "state"))
    original_log = store.log_event
    try:
        store.log_event = Mock(side_effect=OSError("event log failed"))
        with pytest.raises(OSError, match="event log failed"):
            service.extract_batch_glossary(glossary, store, 0, 0, _batch(), {}, "Alpha arrives.")
        # Terms were committed, but the checkpoint event was not.
        assert [(t.source, t.target) for t in glossary.all_terms()] == [("Alpha", "阿尔法")]
        assert store.list_events(event_type="batch_glossary_extracted") == []
        assert store.completed_batch_glossary_keys(0) == set()

        store.log_event = original_log
        summary = service.extract_batch_glossary(
            glossary, store, 0, 0, _batch(), {}, "Alpha arrives."
        )
        assert summary["inserted"] == 0
        assert summary["unchanged"] == 1
        assert len(glossary.all_terms()) == 1
        events = store.list_events(event_type="batch_glossary_extracted")
        assert len(events) == 1
        assert events[0]["summary"]["unchanged"] == 1
        assert store.completed_batch_glossary_keys(0) == {"0:1"}
    finally:
        store.close()
        glossary.close()


def _prepared_store(tmp_path: Path) -> FileStorage:
    store = FileStorage(str(tmp_path / "state"))
    store.save_chapter(Chapter(index=0, segments=[Segment(index=0, source="ああ")]))
    store.save_manifest(
        {
            "title": "Synthetic Book",
            "fmt": "txt",
            "source_sha256": "a" * 64,
            "source_lang": "ja",
            "target_lang": "zh",
            "chapters": [{"index": 0, "title": "", "status": "pending"}],
        }
    )
    return store


def test_r01_resume_retries_failed_batch_and_skips_completed_batch(tmp_path):
    """A translation batch whose glossary extraction failed is retried on resume; an
    already completed checkpoint is not extracted again."""
    store = _prepared_store(tmp_path)
    config = fake_pipeline_config(str(tmp_path / "state"))
    config.pipeline.polish = False
    config.pipeline.annotation_alignment = False
    config.pipeline.glossary_note_workers = False
    glossary_attempts = {"n": 0}

    def flaky_handler(messages, operation, json_mode):
        if "terminology" in messages[0]["content"] and "extractor" in messages[0]["content"]:
            glossary_attempts["n"] += 1
            if glossary_attempts["n"] == 1:
                raise ProviderRequestError(
                    provider="fake",
                    operation="glossary.extract",
                    error_type="rate_limit",
                    status_code=429,
                    reason="rate_limited",
                    resumable=True,
                )
        return routing_handler(messages, operation, json_mode)

    first = Orchestrator(config, client=FakeClient(handler=flaky_handler))
    with pytest.raises(ProviderRequestError):
        first._translation.translate_chapter(
            0,
            store,
            store,
            "",
            translation_history={},
            source_corpus="ああ",
            annotation_context_registry=None,
        )
    chapter = store.load_chapter(0)
    assert chapter.text_segments[0].target is not None
    assert store.completed_batch_glossary_keys(0) == set()
    assert store.list_events(event_type="batch_glossary_extracted") == []
    assert store.load_manifest()["chapters"][0]["status"] == "pending"

    # Resume: translation target is already present, so no translation model call is
    # needed; glossary extraction must run and advance both checkpoint and completion.
    calls: list[str] = []

    def resume_handler(messages, operation, json_mode):
        calls.append(operation)
        return routing_handler(messages, operation, json_mode)

    resumed = Orchestrator(config, client=FakeClient(handler=resume_handler))
    resumed._translation.translate_chapter(
        0,
        store,
        store,
        "",
        translation_history={},
        source_corpus="ああ",
        annotation_context_registry=None,
    )
    assert store.completed_batch_glossary_keys(0) == {"0:1"}
    assert len(store.list_events(event_type="batch_glossary_extracted")) == 1
    assert store.load_manifest()["chapters"][0]["status"] == "done"
    assert "translation.body" not in calls
    assert all(t.source for t in store.all_terms())

    # A completed chapter is outside the translation target set, so a later workflow
    # run does not revisit or re-checkpoint its finished batch.
    inputs = TranslationService.load_translation_inputs(store)
    assert inputs.targets == []
    assert len(store.list_events(event_type="batch_glossary_extracted")) == 1
    store.close()


def test_r01_sdk_term_extractor_remains_best_effort_for_public_api():
    from wenyi_core.steps.terms import TermExtractor
    from wenyi_core.text.units import Unit

    model = FakeClient(handler=lambda *_: "not json")
    result = TermExtractor(model, "en", "zh").extract([Unit("A", target="甲")])
    assert result == []
