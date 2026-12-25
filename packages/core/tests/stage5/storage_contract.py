"""Shared storage contract scenarios runnable on FileStorage and SqliteStorage.

Inputs and expected results are identical wherever the two local adapters implement the
same protocol. Known cross-backend differences are asserted in their own cases and
labelled ``documented_difference`` instead of being forced into a fake pass. The
PostgreSQL hook only reports whether an isolated service is configured; it never fakes
PostgreSQL results.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from wenyi_core.llm.usage import UsageSample, UsageTracker, empty_usage
from wenyi_core.models.document import Chapter, Document, Segment
from wenyi_core.models.glossary import GlossaryTerm

from tests.stage5.synthetic import close_storage, make_storage

BACKENDS = ("file", "sqlite")
BASELINE = "main @ f85d2229"

EXPECTED_DIFFERENCES: dict[str, str] = {
    "formal_artifact_write": (
        "FileStorage reserves manifest.json and chapters/chN.json for its formal write "
        "methods and rejects generic write_artifact/delete_artifact on them. SqliteStorage "
        "stores them in the same artifacts table, so generic writes succeed."
    ),
    "event_row_shape": (
        "SqliteStorage.list_events adds persisted _id and _ts fields to each row; "
        "FileStorage returns the JSONL records as written. Event names and ordering match."
    ),
    "readonly_snapshot": (
        "Both backends offer non-mutating all_terms()/manifest/chapter reads when opened "
        "with create=False. FileStorage.stats() and glossary mutators open the glossary "
        "database read-write, so this contract exercise limits readonly checks to reads."
    ),
}


def postgres_contract_hook(database_url: str | None = None) -> dict[str, Any]:
    """Report PostgreSQL availability honestly; never synthesize a pass."""
    url = database_url if database_url is not None else os.environ.get("WENYI_TEST_DATABASE_URL")
    if not url:
        return {
            "backend": "postgres",
            "status": "not_run",
            "hook": "designed",
            "env_var": "WENYI_TEST_DATABASE_URL",
            "claimed": False,
            "reason": "No isolated PostgreSQL service configured; no PG contract result is claimed.",
        }
    return {
        "backend": "postgres",
        "status": "not_run",
        "hook": "designed",
        "env_var": "WENYI_TEST_DATABASE_URL",
        "claimed": False,
        "reason": (
            "WENYI_TEST_DATABASE_URL is set, but the Stage 5 offline harness has no isolated "
            "pool fixture wired; no PostgreSQL assertions were executed."
        ),
    }


def contract_document(case_root: str | Path) -> tuple[Document, str]:
    """Write a tiny synthetic source file and return its Document and SHA-256."""
    root = Path(case_root)
    root.mkdir(parents=True, exist_ok=True)
    source = root / "contract_source.txt"
    source.write_text("Synthetic contract source.\n", encoding="utf-8")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    document = Document(
        title="Stage 5 Contract Book",
        source_lang="en",
        target_lang="zh",
        fmt="text",
        source_path=str(source),
        meta={"synthetic": True},
        chapters=[
            Chapter(
                index=0,
                title="Contract Chapter One",
                href="contract/ch1.xhtml",
                meta={"toc_entry_id": "toc-0", "source_digest": "synthetic-digest-0"},
                segments=[
                    Segment(index=0, source="Alpha waits.", anchor="a0"),
                    Segment(index=1, source="Beta answers.", target=""),
                ],
            ),
            Chapter(
                index=1,
                title="Contract Chapter Two",
                href="contract/ch2.xhtml",
                meta={"toc_entry_id": "toc-1", "source_digest": "synthetic-digest-1"},
                segments=[Segment(index=0, source="Gamma leaves.")],
            ),
        ],
    )
    return document, digest


def _tree_fingerprint(root: Path) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    if not root.is_dir():
        return result
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        # Lock bookkeeping files and SQLite's shared-memory index change mtime on read.
        if path.name.endswith((".lock", "-shm")):
            continue
        stat = path.stat()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        result[path.relative_to(root).as_posix()] = {
            "bytes": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "sha256": digest,
        }
    return result


def _case_manifest_and_init(backend: str, case_root: Path) -> dict[str, Any]:
    document, digest = contract_document(case_root)
    store = make_storage(backend, case_root / "state")
    second = None
    try:
        assert store.exists() is False
        try:
            store.load_manifest()
            raise AssertionError("load_manifest should raise before initialization")
        except FileNotFoundError:
            pass
        staged = store.stage_document(document, source_hash=digest)
        assert staged["source_sha256"] == digest
        assert [entry["status"] for entry in staged["chapters"]] == ["pending", "pending"]
        assert store.exists() is False, "staged chapters must not commit a manifest"
        store.save_manifest({**staged, "initialized": True})
        assert store.exists() is True
        manifest = store.load_manifest()
        assert manifest["initialized"] is True
        assert len(manifest["chapters"]) == 2
        chapter0 = store.load_chapter(0)
        assert chapter0.title == "Contract Chapter One"
        assert chapter0.segments[1].target == ""
        assert store.load_chapter(1).segments[0].source == "Gamma leaves."
        assert store.ensure_source_identity(document.source_path) == digest
        try:
            store.ensure_source_identity(document.source_path, actual_sha256="0" * 64)
            raise AssertionError("source identity mismatch should raise")
        except ValueError:
            pass

        second = make_storage(backend, case_root / "state2")
        second.begin_initialization(digest)
        initialized = second.init_from_document(document)
        assert initialized["initialized"] is True
        assert second.exists() is True
        assert second.load_manifest()["source_sha256"] == digest
        assert second.pending_chapters() == [0, 1]
        second.set_chapter_status(1, "done")
        assert second.pending_chapters() == [0]
        assert second.load_manifest()["chapters"][1]["status"] == "done"
        return {
            "staged_without_manifest": True,
            "manifest_chapter_count": len(manifest["chapters"]),
            "empty_target_preserved": chapter0.segments[1].target == "",
            "source_identity_checked": True,
            "init_from_document": True,
            "pending_after_status": second.pending_chapters(),
        }
    finally:
        if second is not None:
            close_storage(second, backend)
        close_storage(store, backend)


def _case_artifacts_records_keys(backend: str, case_root: Path) -> dict[str, Any]:
    store = make_storage(backend, case_root / "state")
    try:
        assert store.read_artifact("custom/data.json") is None
        store.write_artifact("custom/data.json", {"label": "合成", "n": 1})
        assert store.read_artifact("custom/data.json") == {"label": "合成", "n": 1}
        store.write_artifact("custom/data.json", {"label": "合成", "n": 2})
        assert store.read_artifact("custom/data.json")["n"] == 2
        assert store.list_artifacts("custom/") == ["custom/data.json"]
        assert "custom/data.json" in store.list_artifacts()

        records = [{"index": 0, "value": "甲"}, {"index": 1, "value": "乙"}]
        for record in records:
            store.append_artifact_record("custom/stream.jsonl", record)
        assert store.read_artifact_records("custom/stream.jsonl") == records
        assert store.list_artifacts("custom/") == ["custom/data.json", "custom/stream.jsonl"]

        store.delete_artifact("custom/stream.jsonl")
        assert store.read_artifact_records("custom/stream.jsonl") == []
        assert "custom/stream.jsonl" not in store.list_artifacts("custom/")
        store.delete_artifact("custom/data.json")
        assert store.read_artifact("custom/data.json") is None
        assert store.list_artifacts("custom/") == []
        store.delete_artifact("custom/data.json")

        invalid_keys = ["", "../x.json", "/abs.json", "a//b.json", "a\\b.json", "C:/x.json"]
        rejected: list[str] = []
        for key in invalid_keys:
            try:
                store.write_artifact(key, {"value": 1})
                raise AssertionError(f"invalid artifact key accepted: {key!r}")
            except ValueError:
                rejected.append(key)
        assert len(rejected) == len(invalid_keys)
        return {
            "roundtrip_update_delete": True,
            "record_order_preserved": True,
            "invalid_keys_rejected": len(rejected),
        }
    finally:
        close_storage(store, backend)


def _case_events_and_checkpoints(backend: str, case_root: Path) -> dict[str, Any]:
    store = make_storage(backend, case_root / "state")
    try:
        store.log_event("synthetic_started", note="合成")
        store.log_event("batch_glossary_extracted", chapter=1, start_index=0, count=3)
        store.log_event("batch_glossary_extracted", chapter=1, start_index=3, count=2)
        store.log_event("synthetic_finished", chapter=1, start_index=0)
        events = store.list_events(limit=0)
        assert [event["event"] for event in events] == [
            "synthetic_started",
            "batch_glossary_extracted",
            "batch_glossary_extracted",
            "synthetic_finished",
        ]
        filtered = store.list_events(event_type="batch_glossary_extracted")
        assert [(e["chapter"], e["start_index"], e["count"]) for e in filtered] == [
            (1, 0, 3),
            (1, 3, 2),
        ]
        latest = store.list_events(limit=1)
        assert len(latest) == 1 and latest[0]["event"] == "synthetic_finished"
        assert store.completed_batch_glossary_keys(1) == {"0:3", "3:2"}
        assert store.completed_batch_glossary_keys(0) == set()
        extra_fields = sorted(set(events[0]) - {"ts", "event", "note"})
        allowed_extra = {"_id", "_ts"} if backend == "sqlite" else set()
        assert set(extra_fields) <= allowed_extra, extra_fields
        return {
            "events": len(events),
            "filtered": len(filtered),
            "latest_event": latest[0]["event"],
            "checkpoint_keys": sorted(store.completed_batch_glossary_keys(1)),
            "extra_event_fields": extra_fields,
        }
    finally:
        close_storage(store, backend)


def _case_usage_commit_recover(backend: str, case_root: Path) -> dict[str, Any]:
    store = make_storage(backend, case_root / "state")
    try:
        tracker = UsageTracker()
        tracker.record(
            "cheap",
            UsageSample(prompt_tokens=7, completion_tokens=3, total_tokens=10),
            "synthetic.stage",
        )
        usage = tracker.summary()
        store.save_usage(empty_usage())
        store.prepare_usage_commit({"usage.json": usage, "reviews/review-001/usage.json": usage})
        assert store.load_usage()["totals"]["calls"] == 0
        assert store.read_artifact("usage-pending.json") is not None
        store.recover_usage()
        store.recover_usage()
        assert store.load_usage() == usage
        assert store.read_artifact("reviews/review-001/usage.json") == usage
        assert store.read_artifact("usage-pending.json") is None

        store.prepare_usage_commit({"usage.json": usage, "reviews/review-002/usage.json": usage})
        store.save_usage(empty_usage())
        try:
            store.recover_usage()
            raise AssertionError("interference should be detected")
        except ValueError as error:
            assert "changed outside" in str(error)
        pending_after_interference = store.read_artifact("usage-pending.json") is not None

        bad_destinations = [
            {"custom/usage.json": usage},
            {"reviews/not-a-review/usage.json": usage},
        ]
        rejected = 0
        for ledgers in bad_destinations:
            try:
                store.prepare_usage_commit(ledgers)
                raise AssertionError("invalid usage ledger destination accepted")
            except ValueError as error:
                assert "usage" in str(error).lower()
                rejected += 1
        return {
            "journal_before_publish": True,
            "recover_idempotent": True,
            "calls": usage["totals"]["calls"],
            "interference_detected": True,
            "pending_after_interference": pending_after_interference,
            "invalid_destinations_rejected": rejected,
        }
    finally:
        close_storage(store, backend)


def _case_chapter_and_export_snapshot(backend: str, case_root: Path) -> dict[str, Any]:
    document, digest = contract_document(case_root)
    store = make_storage(backend, case_root / "state")
    try:
        store.init_from_document(document)
        chapter = store.load_chapter(0)
        chapter.segments[0].target = "T-zero"
        store.save_chapter(chapter)
        assert store.load_chapter(0).segments[0].target == "T-zero"

        chapter_two = store.load_chapter(1)
        chapter_two.segments[0].target = "T-one"
        store.save_chapter_with_status(chapter_two, "done")
        assert store.load_chapter(1).segments[0].target == "T-one"
        assert store.load_manifest()["chapters"][1]["status"] == "done"
        assert store.pending_chapters() == [0]

        snapshot = store.create_export_snapshot(actual_sha256=digest)
        assert snapshot.load_manifest() == store.load_manifest()
        assert snapshot.load_chapter(0).segments[0].target == "T-zero"
        chapter = store.load_chapter(0)
        chapter.segments[0].target = "T-zero-updated"
        store.save_chapter(chapter)
        assert snapshot.load_chapter(0).segments[0].target == "T-zero"
        mutated = snapshot.load_manifest()
        mutated["title"] = "mutated"
        assert snapshot.load_manifest()["title"] == "Stage 5 Contract Book"
        try:
            snapshot.load_chapter(99)
            raise AssertionError("snapshot should not invent chapters")
        except FileNotFoundError:
            pass
        try:
            store.create_export_snapshot(actual_sha256="f" * 64)
            raise AssertionError("wrong source digest should be rejected")
        except ValueError:
            pass

        assert store.read_artifact("manifest.json") == store.load_manifest()
        assert store.read_artifact("chapters/ch0.json") == store.load_chapter(0).model_dump()
        return {
            "save_chapter": True,
            "save_chapter_with_status": True,
            "snapshot_detached": True,
            "snapshot_missing_chapter": "FileNotFoundError",
            "snapshot_wrong_digest": "ValueError",
            "formal_artifact_read": True,
        }
    finally:
        close_storage(store, backend)


def _case_glossary_lifecycle(backend: str, case_root: Path) -> dict[str, Any]:
    store = make_storage(backend, case_root / "state")
    try:
        term = GlossaryTerm(
            source="Ann",
            target="安",
            reading="an",
            type="person",
            gender="female",
            aliases=["Annie"],
            note="synthetic",
        )
        assert store.upsert_term(term, chapter=3) == "inserted"
        stored = store.get_term("Ann")
        assert stored == GlossaryTerm(
            source="Ann",
            target="安",
            reading="an",
            type="person",
            gender="female",
            aliases=["Annie"],
            first_chapter=3,
            note="synthetic",
            status="ok",
        )
        assert (
            store.upsert_term(
                GlossaryTerm(
                    source="Ann", target="安", aliases=["Anne"], reading="", gender="", note=""
                ),
                chapter=4,
            )
            == "unchanged"
        )
        stored = store.get_term("Ann")
        assert stored.aliases == ["Annie", "Anne"]
        assert stored.first_chapter == 3
        assert (stored.reading, stored.gender, stored.note) == ("an", "female", "synthetic")

        page, total = store.list_terms_page(q="ann", offset=0, limit=10)
        assert total == 1 and [item.source for item in page] == ["Ann"]
        page, total = store.list_terms_page(term_type="person", offset=0, limit=10)
        assert total == 1 and [item.source for item in page] == ["Ann"]
        page, total = store.list_terms_page(term_type="organization", offset=0, limit=10)
        assert total == 0 and page == []
        assert sorted(item.source for item in store.get_terms(["Ann", "Missing"])) == ["Ann"]
        assert store.get_terms(["Missing"]) == []
        assert [item.source for item in store.terms_in([stored], "Annie met Ann.")] == ["Ann"]
        assert store.terms_in([stored], "Anna") == []

        assert store.upsert_term(GlossaryTerm(source="Ann", target="安妮"), chapter=4) == "conflict"
        stored = store.get_term("Ann")
        assert stored.target == "安" and stored.status == "conflict"
        conflicts = store.open_conflicts()
        assert len(conflicts) == 1
        conflict = conflicts[0]
        assert (
            conflict["source"],
            conflict["existing_target"],
            conflict["proposed_target"],
            conflict["chapter"],
            conflict["resolved"],
        ) == ("Ann", "安", "安妮", 4, 0)
        assert store.stats() == {"terms": 1, "open_conflicts": 1}

        assert store.resolve_term("Ann", "安妮") is True
        stored = store.get_term("Ann")
        assert stored.target == "安妮" and stored.status == "ok"
        assert len(store.open_conflicts()) == 1
        store.mark_conflicts_resolved("Ann")
        assert store.open_conflicts() == []
        assert store.stats() == {"terms": 1, "open_conflicts": 0}
        assert store.resolve_term("Missing", "x") is False

        assert store.delete_term("Ann") is True
        assert store.get_term("Ann") is None
        assert store.delete_term("Ann") is False
        assert store.stats() == {"terms": 0, "open_conflicts": 0}
        return {
            "inserted": True,
            "unchanged_alias_merge": ["Annie", "Anne"],
            "conflict_preserved_target": "安",
            "conflict_logged": True,
            "resolved": True,
            "deleted": True,
        }
    finally:
        close_storage(store, backend)


def _case_state_lock_nested_rollback(backend: str, case_root: Path) -> dict[str, Any]:
    store = make_storage(backend, case_root / "state")
    try:
        store.write_artifact("lock/inner.json", {"stage": "before"})
        with store.state_lock():
            store.write_artifact("lock/outer.json", {"stage": "kept"})
            try:
                with store.state_lock():
                    store.write_artifact("lock/inner.json", {"stage": "inner-write"})
                    raise RuntimeError("injected inner failure")
            except RuntimeError:
                pass
            inner_while_outer_open = store.read_artifact("lock/inner.json")
        inner_after_commit = store.read_artifact("lock/inner.json")
        outer_after_commit = store.read_artifact("lock/outer.json")

        try:
            with store.state_lock():
                store.write_artifact("lock/outer.json", {"stage": "outer-failed"})
                store.write_artifact("lock/second.json", {"stage": "outer-failed"})
                raise RuntimeError("injected outer failure")
        except RuntimeError:
            pass
        outer_after_failure = store.read_artifact("lock/outer.json")
        second_after_failure = store.read_artifact("lock/second.json")

        # Stage 6 unified FileStorage's state_lock rollback with SQLite savepoints.
        assert inner_while_outer_open == {"stage": "before"}
        assert inner_after_commit == {"stage": "before"}
        assert outer_after_commit == {"stage": "kept"}
        assert outer_after_failure == {"stage": "kept"}
        assert second_after_failure is None
        return {
            "verdict": "transactional_rollback",
            "semantics": (
                "SqliteStorage uses transactions/savepoints; FileStorage journals file "
                "writes in memory and restores them on nested or outer failure."
            ),
            "inner_while_outer_open": inner_while_outer_open,
            "inner_after_commit": inner_after_commit,
            "outer_after_failure": outer_after_failure,
            "second_after_failure": second_after_failure,
        }
    finally:
        close_storage(store, backend)


def _case_formal_artifact_write(backend: str, case_root: Path) -> dict[str, Any]:
    store = make_storage(backend, case_root / "state")
    try:
        if backend == "file":
            outcomes = {}
            for key, value in (
                ("manifest.json", {"title": "Injected", "chapters": []}),
                ("chapters/ch0.json", {"index": 0, "segments": []}),
            ):
                try:
                    store.write_artifact(key, value)
                    raise AssertionError(f"FileStorage accepted formal artifact write: {key}")
                except ValueError as error:
                    assert "reserved" in str(error)
                    outcomes[key] = f"ValueError: {error}"
            return {
                "verdict": "file_rejects_formal_generic_write",
                "expected_difference": EXPECTED_DIFFERENCES["formal_artifact_write"],
                "outcomes": outcomes,
            }
        manifest = {"title": "Injected", "chapters": [{"index": 0, "status": "pending"}]}
        store.write_artifact("manifest.json", manifest)
        assert store.read_artifact("manifest.json") == manifest
        assert store.load_manifest() == manifest
        chapter = {"index": 0, "title": "Injected", "segments": [], "meta": {}}
        store.write_artifact("chapters/ch0.json", chapter)
        assert store.load_chapter(0).title == "Injected"
        return {
            "verdict": "sqlite_accepts_generic_formal_write",
            "expected_difference": EXPECTED_DIFFERENCES["formal_artifact_write"],
            "manifest_written": True,
            "chapter_written": True,
        }
    finally:
        close_storage(store, backend)


def _case_readonly_snapshot(backend: str, case_root: Path) -> dict[str, Any]:
    document, digest = contract_document(case_root)
    state_dir = case_root / "state"
    store = make_storage(backend, state_dir)
    try:
        store.init_from_document(document)
        assert store.upsert_term(GlossaryTerm("Ann", "安")) == "inserted"
        store.write_artifact("custom/note.json", {"note": "synthetic"})
    finally:
        close_storage(store, backend)
    before = _tree_fingerprint(state_dir)
    readonly = make_storage(backend, state_dir, create=False)
    try:
        terms = readonly.all_terms()
        manifest = readonly.load_manifest()
        chapter = readonly.load_chapter(0)
        note = readonly.read_artifact("custom/note.json")
        checks = {
            "all_terms": [term.source for term in terms],
            "manifest_title": manifest["title"],
            "chapter_title": chapter.title,
            "note": note,
            "source_sha256": digest,
        }
    finally:
        close_storage(readonly, backend)
    after = _tree_fingerprint(state_dir)
    assert before == after, "read-only inspection changed state files"
    assert checks["all_terms"] == ["Ann"]
    assert checks["manifest_title"] == "Stage 5 Contract Book"
    assert checks["chapter_title"] == "Contract Chapter One"
    assert checks["note"] == {"note": "synthetic"}

    missing_dir = case_root / "missing_state"
    missing_dir.mkdir()
    missing_before = _tree_fingerprint(missing_dir)
    empty_read = make_storage(backend, missing_dir, create=False)
    try:
        assert empty_read.all_terms() == []
        try:
            empty_read.load_manifest()
            raise AssertionError("missing state should not have a manifest")
        except FileNotFoundError:
            pass
    finally:
        close_storage(empty_read, backend)
    missing_after = _tree_fingerprint(missing_dir)
    assert missing_before == missing_after == {}
    return {
        "verdict": "readonly_inspection_unchanged",
        "expected_difference": EXPECTED_DIFFERENCES["readonly_snapshot"],
        "state_files_unchanged": len(before),
        "missing_state_files_created": len(missing_after),
        "read_values": checks,
    }


def _case_backup_restore_roundtrip(backend: str, case_root: Path) -> dict[str, Any]:
    document, digest = contract_document(case_root)
    state_dir = case_root / "state"
    store = make_storage(backend, state_dir)
    try:
        store.init_from_document(document)
        chapter = store.load_chapter(0)
        chapter.segments[0].target = "T-zero"
        store.save_chapter_with_status(chapter, "done")
        assert store.upsert_term(GlossaryTerm("Ann", "安"), chapter=0) == "inserted"
        tracker = UsageTracker()
        tracker.record(
            "cheap",
            UsageSample(prompt_tokens=4, completion_tokens=2, total_tokens=6),
            "synthetic.backup",
        )
        usage = tracker.summary()
        store.save_usage(usage)
        store.log_event("synthetic_backup_point", chapter=0)
        store.write_artifact("reviews/review-001/result.json", {"review_id": "review-001"})
    finally:
        close_storage(store, backend)

    backup_dir = case_root / "backup"
    restore_root = case_root / "restore"
    backup_dir.mkdir(parents=True, exist_ok=True)
    restore_state = restore_root / "state"
    restore_root.mkdir(parents=True, exist_ok=True)
    if backend == "sqlite":
        for suffix in ("", "-wal", "-shm"):
            sidecar = Path(str(state_dir / "state.sqlite3") + suffix)
            if sidecar.exists():
                shutil.copy2(sidecar, Path(str(backup_dir / "state.sqlite3") + suffix))
        restore_state.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_dir / "state.sqlite3", restore_state / "state.sqlite3")
    else:
        shutil.copytree(state_dir, backup_dir / "state")
        shutil.copytree(backup_dir / "state", restore_state)

    restored = make_storage(backend, restore_state, create=False)
    try:
        manifest = restored.load_manifest()
        chapter = restored.load_chapter(0)
        term = restored.get_term("Ann")
        usage_restored = restored.load_usage()
        events = restored.list_events(limit=0)
        review = restored.load_latest_review_result()
        assert manifest["source_sha256"] == digest
        assert chapter.segments[0].target == "T-zero"
        assert manifest["chapters"][0]["status"] == "done"
        assert term is not None and term.target == "安"
        assert usage_restored == usage
        assert [event["event"] for event in events] == ["synthetic_backup_point"]
        assert review == {"review_id": "review-001"}
        return {
            "manifest_chapters": len(manifest["chapters"]),
            "chapter_target": chapter.segments[0].target,
            "chapter_status": manifest["chapters"][0]["status"],
            "glossary_target": term.target,
            "usage_calls": usage_restored["totals"]["calls"],
            "events": len(events),
            "latest_review": review["review_id"],
        }
    finally:
        close_storage(restored, backend)


CASES: list[tuple[str, Any, str, str]] = [
    (
        "manifest_and_init",
        _case_manifest_and_init,
        "same",
        "Manifest staging, commit-last init, source identity and chapter status",
    ),
    (
        "artifacts_records_and_keys",
        _case_artifacts_records_keys,
        "same",
        "Artifact create/read/update/delete, JSONL records and key validation",
    ),
    (
        "events_and_checkpoints",
        _case_events_and_checkpoints,
        "same",
        "Event append/order/filter and batch glossary checkpoint keys",
    ),
    (
        "usage_commit_recover",
        _case_usage_commit_recover,
        "same",
        "Usage journal prepare/recover, idempotence, interference and destination checks",
    ),
    (
        "chapter_and_export_snapshot",
        _case_chapter_and_export_snapshot,
        "same",
        "Chapter saves, status, detached export snapshot and formal artifact reads",
    ),
    (
        "glossary_lifecycle",
        _case_glossary_lifecycle,
        "same",
        "Glossary insert/unchanged alias merge/conflict/resolve/delete and queries",
    ),
    (
        "state_lock_nested_rollback",
        _case_state_lock_nested_rollback,
        "same",
        "Nested and outer state_lock failure semantics",
    ),
    (
        "formal_artifact_write",
        _case_formal_artifact_write,
        "documented_difference",
        "Generic write_artifact on manifest/chapter keys",
    ),
    (
        "readonly_snapshot",
        _case_readonly_snapshot,
        "documented_difference",
        "Read-only inspection leaves state bytes and timestamps unchanged",
    ),
    (
        "backup_restore_roundtrip",
        _case_backup_restore_roundtrip,
        "same",
        "Closed-state backup copy restores manifest, chapter, glossary, usage, events and review result",
    ),
]


def run_storage_contract(backend: str, work_root: str | Path) -> dict[str, Any]:
    """Run every contract case for one local backend in isolated directories."""
    if backend not in BACKENDS:
        raise ValueError(f"Unsupported local backend: {backend!r}")
    root = Path(work_root)
    results: list[dict[str, Any]] = []
    for name, function, expectation, description in CASES:
        case_root = root / backend / name
        if case_root.exists():
            shutil.rmtree(case_root)
        case_root.mkdir(parents=True, exist_ok=True)
        started = time.perf_counter()
        try:
            evidence = function(backend, case_root)
            status = "pass"
            error = None
        except Exception as exc:  # noqa: BLE001 - report every case instead of stopping early
            evidence = {}
            status = "fail"
            error = f"{type(exc).__name__}: {exc}"
        results.append(
            {
                "name": name,
                "status": status,
                "expectation": expectation,
                "description": description,
                "duration_ms": round((time.perf_counter() - started) * 1000.0, 3),
                "evidence": evidence,
                "error": error,
            }
        )
    passed = sum(1 for item in results if item["status"] == "pass")
    return {
        "backend": backend,
        "cases": results,
        "summary": {
            "cases": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "expected_differences": [
                item["name"] for item in results if item["expectation"] == "documented_difference"
            ],
        },
        "expected_differences": EXPECTED_DIFFERENCES,
    }


def run_all_contracts(work_root: str | Path, *, database_url: str | None = None) -> dict[str, Any]:
    root = Path(work_root)
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "baseline": BASELINE,
        "backends": {backend: run_storage_contract(backend, root) for backend in BACKENDS},
        "expected_differences": EXPECTED_DIFFERENCES,
        "postgres": postgres_contract_hook(database_url),
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-root", required=True)
    parser.add_argument("--out", required=True)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    report = run_all_contracts(args.work_root)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for backend, result in report["backends"].items():
        print(backend, json.dumps(result["summary"], ensure_ascii=False))
    print("postgres", json.dumps(report["postgres"], ensure_ascii=False))
    return 0


if __name__ == "__main__":  # pragma: no cover - lab runner entry
    raise SystemExit(main())
