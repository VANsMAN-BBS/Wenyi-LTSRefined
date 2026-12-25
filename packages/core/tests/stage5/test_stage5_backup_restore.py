"""SQLite-only backup/restore verification using synthetic temporary state."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest
from wenyi_core.errors import WenyiError
from wenyi_core.models.glossary import GlossaryTerm
from wenyi_core.storage.sqlite import SqliteStorage

from tests.stage5.integrity import full_integrity_report, snapshot_storage
from tests.stage5.synthetic import SyntheticParams, generate_project

BACKUP_PARAMS = SyntheticParams(
    name="backup_small",
    chapters=4,
    segments_per_chapter=20,
    seed=7,
    term_count=4,
    conflict_count=1,
    resolved_conflicts=0,
    review_runs=1,
    review_artifacts_per_run=1,
)


def _generated_state(tmp_path: Path):
    report = generate_project(BACKUP_PARAMS, tmp_path / "project", backend="sqlite")
    state_dir = Path(report["state_dir"])
    return report, state_dir, state_dir / "state.sqlite3"


def _copy_state(source_state: Path, destination_state: Path) -> None:
    destination_state.mkdir(parents=True, exist_ok=True)
    source_db = source_state / "state.sqlite3"
    for suffix in ("", "-wal", "-shm"):
        sidecar = Path(str(source_db) + suffix)
        if sidecar.exists():
            shutil.copy2(sidecar, Path(str(destination_state / "state.sqlite3") + suffix))


def test_quiescent_file_copy_restore_roundtrip(tmp_path):
    report, state_dir, database = _generated_state(tmp_path)
    backup_state = tmp_path / "backup_state"
    restored_state = tmp_path / "restored_state"
    _copy_state(state_dir, backup_state)
    assert (backup_state / "state.sqlite3").is_file()
    _copy_state(backup_state, restored_state)

    original = SqliteStorage(str(state_dir), create=False)
    try:
        original_snapshot = snapshot_storage(original)
    finally:
        original.close_all()
    restored = SqliteStorage(str(restored_state), create=False)
    try:
        restored_snapshot = snapshot_storage(restored)
        full = full_integrity_report(restored)
    finally:
        restored.close_all()
    assert restored_snapshot == original_snapshot
    assert full["findings"] == []
    assert full["fingerprint"]["database"]["quick_check"] == "ok"
    assert restored_snapshot["manifest"]["title"] == "Synthetic Book backup_small seed=7"
    assert restored_snapshot["glossary"]["stats"] == {"terms": 4, "open_conflicts": 1}
    assert restored_snapshot["events"]["count"] == report["counts"]["events"]
    assert database.is_file()


def test_online_sqlite_backup_api_captures_uncheckpointed_wal_writes(tmp_path):
    report, state_dir, database = _generated_state(tmp_path)
    store = SqliteStorage(str(state_dir), create=True)
    try:
        store.write_artifact("custom/online-marker.json", {"online": True, "n": 7})
        assert store.upsert_term(GlossaryTerm("Online", "在线")) == "inserted"
        wal_path = Path(str(database) + "-wal")
        assert wal_path.exists(), "expected WAL activity while the store is open"
        backup_state = tmp_path / "online_backup"
        backup_state.mkdir()
        source = sqlite3.connect(str(database))
        destination = sqlite3.connect(str(backup_state / "state.sqlite3"))
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
    finally:
        store.close_all()

    original = SqliteStorage(str(state_dir), create=False)
    try:
        original_snapshot = snapshot_storage(original)
    finally:
        original.close_all()
    restored = SqliteStorage(str(backup_state), create=False)
    try:
        assert restored.load_manifest()["title"] == "Synthetic Book backup_small seed=7"
        assert restored.read_artifact("custom/online-marker.json") == {"online": True, "n": 7}
        assert restored.get_term("Online").target == "在线"
        assert full_integrity_report(restored)["findings"] == []
        restored_snapshot = snapshot_storage(restored)
    finally:
        restored.close_all()
    assert restored_snapshot == original_snapshot
    assert report["counts"]["review_runs"] == 1


def test_db_only_copy_while_wal_active_silently_loses_uncheckpointed_artifact(tmp_path):
    _, state_dir, database = _generated_state(tmp_path)
    store = SqliteStorage(str(state_dir), create=True)
    try:
        store.write_artifact("custom/uncheckpointed.json", {"only_in_wal": True})
        assert Path(str(database) + "-wal").exists()
        naive_state = tmp_path / "naive_db_only"
        naive_state.mkdir()
        # Simulates copying only the main database file while Wenyi is still running.
        shutil.copy2(database, naive_state / "state.sqlite3")
    finally:
        store.close_all()

    naive = SqliteStorage(str(naive_state), create=False)
    try:
        assert naive.load_manifest()["title"] == "Synthetic Book backup_small seed=7"
        assert naive.read_artifact("custom/uncheckpointed.json") is None
        # The stale copy looks structurally clean; the missing tail write is invisible.
        assert full_integrity_report(naive)["findings"] == []
    finally:
        naive.close_all()

    original = SqliteStorage(str(state_dir), create=False)
    try:
        assert original.read_artifact("custom/uncheckpointed.json") == {"only_in_wal": True}
    finally:
        original.close_all()


def test_corrupted_backup_is_rejected_without_modifying_the_file(tmp_path):
    corrupt_state = tmp_path / "corrupt_state"
    corrupt_state.mkdir()
    database = corrupt_state / "state.sqlite3"
    original_bytes = b"not a sqlite database"
    database.write_bytes(original_bytes)
    store = SqliteStorage(str(corrupt_state), create=False)
    try:
        with pytest.raises(WenyiError) as raised:
            store.load_manifest()
        assert raised.value.code == "database_corrupt"
        assert "backup" in str(raised.value).lower()
    finally:
        store.close_all()
    assert database.read_bytes() == original_bytes


def test_missing_database_is_not_created_by_read_only_open(tmp_path):
    empty_state = tmp_path / "empty_state"
    empty_state.mkdir()
    store = SqliteStorage(str(empty_state), create=False)
    try:
        with pytest.raises(FileNotFoundError):
            store.load_manifest()
        assert store.all_terms() == []
    finally:
        store.close_all()
    assert list(empty_state.iterdir()) == []
