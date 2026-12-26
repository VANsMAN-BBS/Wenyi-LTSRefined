"""Stage 10 P1: shared glossary libraries, task pins and prompt consumption."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from wenyi_backend.context import use_context
from wenyi_core.config import Config
from wenyi_core.glossary.catalog import (
    GlossaryPinMissing,
    GlossarySnapshot,
    load_task_glossary_pin,
    pin_task_glossary,
)
from wenyi_core.llm.providers.fake import FakeClient
from wenyi_core.models.document import Chapter, Document, Segment
from wenyi_core.models.glossary import GlossaryTerm
from wenyi_core.pipeline.orchestrator import Orchestrator
from wenyi_desktop.local_backend import LocalBackend
from wenyi_desktop.local_credentials import CredentialStore
from wenyi_desktop.main import create_app, create_context

from tests.fake_llm import routing_handler


def _config(tmp_path: Path) -> Config:
    return Config.from_dict(
        {
            "language": {"source": "en", "target": "zh"},
            "llm": {"preset": "fake"},
            "paths": {"state_dir": str(tmp_path / "state")},
            "pipeline": {
                "review": False,
                "polish": False,
                "book_understanding": False,
                "glossary_note_workers": 0,
                "annotation_alignment": False,
            },
        }
    )


def test_pinned_glossary_terms_are_used_in_actual_translation_prompt(tmp_path):
    source = tmp_path / "book.txt"
    source.write_text("Alpha speaks to the group.\n", encoding="utf-8")
    config = _config(tmp_path)
    preparer = Orchestrator(config, client=FakeClient(routing_handler))
    store = preparer.prepare(str(source))
    try:
        snapshot = GlossarySnapshot.create("project-prompt", [GlossaryTerm("Alpha", "PINNED_TERM")])
        pin_task_glossary(store, "task-glossary", snapshot)
        # The live project glossary changes after the task pin was captured.
        store.upsert_term(GlossaryTerm("Alpha", "LIVE_TERM"))
        assert store.all_terms()[0].target == "LIVE_TERM"

        client = FakeClient(routing_handler)
        runner = Orchestrator(
            config,
            client=client,
            storage=store,
            workflow_run_id="task-glossary",
            require_glossary_pin=True,
        )
        runner.run(str(source))
        body_calls = [call for call in client.calls if call["operation"] == "translation.body"]
        assert body_calls
        prompt_text = "\n".join(
            message["content"] for call in body_calls for message in call["messages"]
        )
        assert "PINNED_TERM" in prompt_text
        assert "LIVE_TERM" not in prompt_text
        assert (
            store.read_artifact("glossary/task-pins/task-glossary.json")["digest"]
            == snapshot.digest
        )
        assert any(
            event.get("event") == "task_glossary_pinned"
            and event.get("snapshot_digest") == snapshot.digest
            for event in store.list_events(event_type="task_glossary_pinned")
        )
        # The translation completed using the pinned task view; live glossary writes remain.
        assert store.load_chapter(0).segments[0].target is not None
        assert store.get_term("Alpha").target == "LIVE_TERM"
    finally:
        store.close()


def test_missing_or_corrupt_task_pin_never_falls_back_to_live_glossary(tmp_path):
    source = tmp_path / "book.txt"
    source.write_text("Alpha speaks.\n", encoding="utf-8")
    config = _config(tmp_path)
    store = Orchestrator(config, client=FakeClient(routing_handler)).prepare(str(source))
    try:
        store.upsert_term(GlossaryTerm("Alpha", "LIVE_TERM"))
        strict = Orchestrator(
            config,
            client=FakeClient(routing_handler),
            storage=store,
            workflow_run_id="missing-pin",
            require_glossary_pin=True,
        )
        with pytest.raises(GlossaryPinMissing):
            strict._runtime.task_glossary_terms(store)
        # Legacy direct callers without a run id can still use the live project glossary.
        assert (
            Orchestrator(config, client=FakeClient(routing_handler), storage=store)
            ._runtime.task_glossary_terms(store)[0]
            .target
            == "LIVE_TERM"
        )
        pin_task_glossary(
            store,
            "corrupt-pin",
            GlossarySnapshot.create("p", [GlossaryTerm("Alpha", "PINNED")]),
        )
        key = "glossary/task-pins/corrupt-pin.json"
        stored = store.read_artifact(key)
        stored["digest"] = "0" * 64
        store.write_artifact(key, stored)
        with pytest.raises(Exception, match="digest"):
            load_task_glossary_pin(store, "corrupt-pin")
    finally:
        store.close()


def test_multiple_projects_share_library_while_task_snapshot_stays_fixed(tmp_path):
    workspace = tmp_path / "workspace"
    backend = LocalBackend(workspace)
    p1 = backend.create_project("One", "en", "zh", {})
    p2 = backend.create_project("Two", "en", "zh", {})
    for pid in (p1, p2):
        source = tmp_path / f"{pid}.txt"
        source.write_text("Alpha.\n", encoding="utf-8")
        store = backend.storage_for(pid)
        try:
            store.init_from_document(
                Document(
                    title="Book",
                    source_path=str(source),
                    fmt="text",
                    source_lang="en",
                    target_lang="zh",
                    chapters=[Chapter(index=0, segments=[Segment(index=0, source="Alpha.")])],
                )
            )
        finally:
            store.close()
    with backend.open_glossary_catalog() as catalog:
        library = catalog.create_library("Shared", "en", "zh")
        catalog.upsert_term(library.library_id, GlossaryTerm("Alpha", "PINNED"))
        catalog.link_project(p1, library.library_id, priority=10)
        catalog.link_project(p2, library.library_id, priority=10)
    first = backend.pin_project_task_glossary(p1, "task-one")
    assert first.terms[0].target == "PINNED"
    # Edit the shared library after task-one started.
    with backend.open_glossary_catalog() as catalog:
        catalog.update_term(library.library_id, "Alpha", GlossaryTerm("Alpha", "UPDATED"))
    second = backend.pin_project_task_glossary(p2, "task-two")
    assert second.terms[0].target == "UPDATED"
    store = backend.storage_for(p1, create=False)
    try:
        old = load_task_glossary_pin(store, "task-one")
        assert old is not None and old.terms[0].target == "PINNED"
        # Resume of p1 reuses the original pin instead of reading the live library.
        resumed = backend.pin_project_task_glossary(
            p1, "task-one-resumed", source_task_id="task-one"
        )
        assert resumed.digest == old.digest
        assert resumed.terms[0].target == "PINNED"
        missing = backend.storage_for(p1, create=False)
        try:
            with pytest.raises(GlossaryPinMissing):
                backend.pin_project_task_glossary(
                    p1, "task-one-lost", source_task_id="does-not-exist"
                )
        finally:
            missing.close()
    finally:
        store.close()
    backend.close()


def test_task_extracted_terms_stay_task_scoped_without_leaking_live_edits(tmp_path):
    source = tmp_path / "book.txt"
    source.write_text("Alpha.\n", encoding="utf-8")
    config = _config(tmp_path)
    store = Orchestrator(config, client=FakeClient(routing_handler)).prepare(str(source))
    try:
        snapshot = GlossarySnapshot.create("project-task-overlay", [])
        pin_task_glossary(store, "task-overlay", snapshot)
        runtime = Orchestrator(
            config,
            client=FakeClient(routing_handler),
            storage=store,
            workflow_run_id="task-overlay",
            require_glossary_pin=True,
        )._runtime
        assert runtime.task_glossary_terms(store) == []
        store.upsert_term(GlossaryTerm("External", "外"))
        assert runtime.task_glossary_terms(store) == []
        runtime.record_task_glossary_terms(store, [GlossaryTerm("Own", "己", first_chapter=0)])
        assert [term.source for term in runtime.task_glossary_terms(store)] == ["Own"]
        assert [term.source for term in runtime.task_glossary_terms(store)] == ["Own"]
        assert load_task_glossary_pin(store, "task-overlay").digest == snapshot.digest
        assert (
            store.read_artifact("glossary/task-pins/task-overlay.extracted.json")["terms"][0][
                "source"
            ]
            == "Own"
        )
    finally:
        store.close()


def test_shared_library_api_import_export_links_and_project_delete(tmp_path):
    workspace = tmp_path / "desktop"
    workspace.mkdir()
    backend = LocalBackend(workspace)
    source = tmp_path / "book.epub"
    source.write_bytes(b"placeholder")
    pid = backend.create_project("API project", "en", "zh", {})
    store = backend.storage_for(pid)
    try:
        store.init_from_document(
            Document(
                title="Book",
                source_path=str(source),
                fmt="epub",
                source_lang="en",
                target_lang="zh",
                chapters=[
                    Chapter(index=0, title="One", segments=[Segment(index=0, source="Alpha.")])
                ],
            )
        )
    finally:
        store.close()
    context = create_context(workspace, credentials=CredentialStore(workspace), api_token="tok")
    with (
        use_context(context),
        TestClient(create_app(context=context), headers={"Authorization": "Bearer tok"}) as client,
    ):
        created = client.post(
            "/glossary/libraries",
            json={"name": "Shared API", "source_lang": "en", "target_lang": "zh"},
        )
        assert created.status_code == 201, created.text
        library = created.json()
        library_id = library["library_id"]
        added = client.post(
            f"/glossary/libraries/{library_id}/terms",
            json={"source": "Alpha", "target": "甲", "aliases": ["A"]},
        )
        assert added.status_code == 201, added.text
        export = client.get(f"/glossary/libraries/{library_id}/export?format=json")
        assert export.status_code == 200
        exported = json.loads(export.text)
        assert exported["terms"][0]["target"] == "甲"
        imported = client.post(
            f"/glossary/libraries/{library_id}/import",
            json={
                "format": "csv",
                "content": "source,target,aliases,note\nBeta,乙,B,note\n",
                "on_conflict": "skip",
            },
        )
        assert imported.status_code == 200, imported.text
        assert imported.json()["imported"] == 1
        csv_export = client.get(f"/glossary/libraries/{library_id}/export?format=csv")
        assert csv_export.status_code == 200 and "Beta,乙" in csv_export.text
        linked = client.post(
            f"/projects/{pid}/glossary/libraries/{library_id}",
            json={"priority": 25, "enabled": True},
        )
        assert linked.status_code == 200, linked.text
        links = client.get(f"/projects/{pid}/glossary/libraries")
        assert links.status_code == 200 and links.json()[0]["library_id"] == library_id
        assert links.json()[0]["priority"] == 25
        # A second project shares the same library, then deletion of one project only unlinks.
        other = backend.create_project("Other", "en", "zh", {})
        with use_context(context):
            other_store = backend.storage_for(other)
            try:
                other_store.init_from_document(
                    Document(
                        title="Other",
                        source_path=str(source),
                        fmt="epub",
                        source_lang="en",
                        target_lang="zh",
                        chapters=[],
                    )
                )
            finally:
                other_store.close()
        assert (
            client.post(f"/projects/{other}/glossary/libraries/{library_id}", json={}).status_code
            == 200
        )
        assert client.delete(f"/projects/{pid}").status_code == 200
        with backend.open_glossary_catalog() as catalog:
            assert catalog.library_projects(library_id) == [other]
            assert catalog.get_library(library_id).name == "Shared API"
            assert len(catalog.list_terms(library_id)) == 2
        assert (
            client.get(f"/projects/{other}/glossary/libraries").json()[0]["library_id"]
            == library_id
        )
        # Explicit library removal is refused while another project is linked.
        assert client.delete(f"/glossary/libraries/{library_id}").status_code == 409
        assert client.delete(f"/glossary/libraries/{library_id}?force=true").status_code == 200
    backend.close()
