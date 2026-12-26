"""P3: independent glossary catalog, project links and recoverable task snapshots."""

from __future__ import annotations

import json

import pytest
from wenyi_core.glossary.catalog import (
    GlossaryCatalog,
    GlossaryLibraryExistsError,
    GlossaryLibraryInUseError,
    GlossarySnapshotConflict,
    GlossarySnapshotCorrupt,
    GlossaryTermConflictError,
    load_task_glossary_pin,
    pin_task_glossary,
)
from wenyi_core.models.glossary import GlossaryTerm
from wenyi_core.storage.sqlite import SqliteStorage


def test_library_lifecycle_and_project_sharing(tmp_path):
    path = tmp_path / "glossary" / "catalog.sqlite3"
    with GlossaryCatalog(path) as catalog:
        library = catalog.create_library("Shared", "en", "zh", description="shared terms")
        assert library.library_id.startswith("glib_")
        assert catalog.create_library("Other", "ja", "zh").library_id != library.library_id
        with pytest.raises(GlossaryLibraryExistsError):
            catalog.create_library("Again", "en", "zh", library_id=library.library_id)
        assert catalog.upsert_term(library.library_id, GlossaryTerm("Amy", "艾米")) == "inserted"
        assert catalog.upsert_term(library.library_id, GlossaryTerm("Amy", "艾米")) == "unchanged"
        with pytest.raises(GlossaryTermConflictError):
            catalog.upsert_term(library.library_id, GlossaryTerm("Amy", "阿米"))
        assert (
            catalog.upsert_term(library.library_id, GlossaryTerm("Amy", "阿米"), overwrite=True)
            == "updated"
        )
        catalog.link_project("p1", library.library_id, priority=10)
        catalog.link_project("p2", library.library_id, priority=20)
        assert catalog.library_projects(library.library_id) == ["p1", "p2"]
        assert catalog.merged_terms("p1")[0].target == "阿米"
        with pytest.raises(GlossaryLibraryInUseError):
            catalog.delete_library(library.library_id)
        assert catalog.delete_library(library.library_id, force=True) is True
        assert catalog.library_projects(library.library_id) == []

    assert path.is_file()
    with GlossaryCatalog(path) as catalog:
        assert [library.name for library in catalog.list_libraries()] == ["Other"]


def test_project_unlink_keeps_library_and_other_project_links(tmp_path):
    with GlossaryCatalog(tmp_path / "glossary.sqlite3") as catalog:
        library = catalog.create_library("Shared", "en", "zh")
        catalog.upsert_term(library.library_id, GlossaryTerm("Amy", "艾米"))
        catalog.link_project("p1", library.library_id)
        catalog.link_project("p2", library.library_id)
        assert catalog.unlink_all_for_project("p1") == 1
        assert catalog.library_projects(library.library_id) == ["p2"]
        assert catalog.merged_terms("p2")[0].source == "Amy"
        assert catalog.get_library(library.library_id).name == "Shared"


def test_import_export_json_csv_and_conflict_modes(tmp_path):
    with GlossaryCatalog(tmp_path / "catalog.sqlite3") as catalog:
        library = catalog.create_library("Base", "en", "zh")
        report = catalog.import_terms(
            library.library_id,
            [
                GlossaryTerm("Amy", "艾米", aliases=["Amelia"], note="person"),
                {"source": "Book", "target": "书"},
            ],
        )
        assert report["imported"] == 2 and report["conflicts"] == 0
        payload = catalog.export_library(library.library_id)
        parsed = json.loads(payload)
        assert parsed["library"]["library_id"] == library.library_id
        assert len(parsed["terms"]) == 2
        imported, counts = catalog.import_library("Imported", "en", "ja", payload, format="json")
        assert counts["imported"] == 2
        assert catalog.export_library(imported.library_id, format="csv").splitlines()[0] == (
            "source,target,reading,type,gender,aliases,note,status"
        )
        csv_payload = "source,target,aliases,note\nAmy,艾米,Amelia,person\n"
        csv_library, csv_counts = catalog.import_library(
            "CSV", "en", "zh", csv_payload, format="csv"
        )
        assert csv_counts["imported"] == 1
        assert catalog.get_term(csv_library.library_id, "Amy").aliases == ["Amelia"]
        skipped = catalog.import_terms(
            csv_library.library_id, [GlossaryTerm("Amy", "不同")], on_conflict="skip"
        )
        assert skipped["skipped"] == 1 and skipped["conflicts"] == 1
        assert catalog.get_term(csv_library.library_id, "Amy").target == "艾米"
        replaced = catalog.import_terms(
            csv_library.library_id, [GlossaryTerm("Amy", "不同")], on_conflict="replace"
        )
        assert replaced["updated"] == 1
        assert catalog.get_term(csv_library.library_id, "Amy").target == "不同"


def test_task_snapshot_is_deterministic_and_pinned_in_project_database(tmp_path):
    catalog_path = tmp_path / "glossary.sqlite3"
    with GlossaryCatalog(catalog_path) as catalog:
        local_library = catalog.create_library("Local", "en", "zh")
        catalog.upsert_term(local_library.library_id, GlossaryTerm("Amy", "艾米"))
        catalog.link_project("p1", local_library.library_id)
        first = catalog.snapshot_project(
            "p1", local_terms=[GlossaryTerm("Book", "书", note="fixed in project")]
        )
        second = catalog.snapshot_project(
            "p1", local_terms=[GlossaryTerm("Book", "书", note="fixed in project")]
        )
        assert first.digest == second.digest
        assert [term.source for term in first.terms] == ["Book", "Amy"]
        assert first.libraries == {local_library.library_id: 1}

    store = SqliteStorage(str(tmp_path / "project"), create=True)
    try:
        pinned = pin_task_glossary(store, "task-1", first)
        assert pinned.digest == first.digest
        assert pin_task_glossary(store, "task-1", first).digest == first.digest
        loaded = load_task_glossary_pin(store, "task-1")
        assert loaded is not None and loaded.digest == first.digest
        assert loaded.terms[0].note == "fixed in project"
        with pytest.raises(GlossarySnapshotConflict):
            pin_task_glossary(store, "task-1", second.__class__.create("p1", []))

        key = "glossary/task-pins/task-1.json"
        corrupt = store.read_artifact(key)
        corrupt["digest"] = "0" * 64
        store.write_artifact(key, corrupt)
        with pytest.raises(GlossarySnapshotCorrupt):
            load_task_glossary_pin(store, "task-1")
    finally:
        store.close_all()


def test_desktop_backend_links_share_library_and_project_delete_only_unlinks(tmp_path):
    from wenyi_core.models.document import Document
    from wenyi_desktop.local_backend import LocalBackend

    workspace = tmp_path / "workspace"
    backend = LocalBackend(workspace)
    p1 = backend.create_project("One", "en", "zh", {})
    p2 = backend.create_project("Two", "en", "zh", {})
    for pid in (p1, p2):
        source = tmp_path / f"{pid}.epub"
        source.write_bytes(b"placeholder")
        store = backend.storage_for(pid)
        try:
            store.init_from_document(
                Document(
                    title="Book",
                    source_path=str(source),
                    fmt="epub",
                    source_lang="en",
                    target_lang="zh",
                    chapters=[],
                )
            )
        finally:
            store.close()
    with backend.open_glossary_catalog() as catalog:
        library = catalog.create_library("Shared", "en", "zh")
        catalog.upsert_term(library.library_id, GlossaryTerm("Amy", "艾米"))
        catalog.link_project(p1, library.library_id)
        catalog.link_project(p2, library.library_id)
    snapshot = backend.pin_project_task_glossary(p1, "task-p1")
    assert [term.source for term in snapshot.terms] == ["Amy"]
    store = backend.storage_for(p1, create=False)
    try:
        pin = load_task_glossary_pin(store, "task-p1")
        assert pin is not None and pin.digest == snapshot.digest
    finally:
        store.close()

    backend.remove_project(p1)
    with backend.open_glossary_catalog() as catalog:
        assert catalog.library_projects(library.library_id) == [p2]
        assert catalog.list_libraries()[0].library_id == library.library_id
        assert catalog.list_terms(library.library_id)[0].source == "Amy"
    assert not backend.project_dir(p1).exists()
    backend.close()
