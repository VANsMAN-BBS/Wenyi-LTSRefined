"""Stage 7 PB-01: SQLite integrity guard and scoped Desktop storage lifecycle."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from wenyi_core.errors import WenyiError
from wenyi_core.models.document import Chapter, Document, Segment
from wenyi_core.storage.integrity import DatabaseIntegrityGuard
from wenyi_core.storage.sqlite import SqliteStorage
from wenyi_desktop.local_backend import LocalBackend
from wenyi_desktop.local_credentials import CredentialStore
from wenyi_desktop.main import DesktopServices, assemble_context, create_app


def _make_database(path):
    store = SqliteStorage(str(path), create=True)
    try:
        store.write_artifact("probe.json", {"value": 1})
    finally:
        store.close_all()


def _initialized_project(tmp_path):
    workspace = tmp_path / "workspace"
    backend = LocalBackend(workspace)
    pid = backend.create_project("Synthetic", "en", "zh", {"template": "标准翻译"})
    source = backend.project_dir(pid) / "source.txt"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("A short paragraph.\n", encoding="utf-8")
    store = backend.storage_for(pid)
    try:
        store.init_from_document(
            Document(
                title="Synthetic",
                source_path=str(source),
                fmt="txt",
                source_lang="en",
                target_lang="zh",
                chapters=[
                    Chapter(
                        index=0,
                        title="Chapter",
                        segments=[Segment(index=0, source="A paragraph.", target="译文")],
                    )
                ],
            )
        )
        manifest = store.load_manifest()
    finally:
        store.close_all()
    backend.set_project_source(
        pid,
        source_path=str(source),
        book_title="Synthetic",
        source_sha256=manifest["source_sha256"],
        fmt="txt",
    )
    return backend, pid


def test_guard_checks_once_per_path_and_default_stays_per_connection(tmp_path, monkeypatch):
    run_dir = tmp_path / "run"
    _make_database(run_dir)
    calls: list[str] = []
    original = SqliteStorage._check_database_integrity

    def counting(self, conn):
        calls.append(self.database_path)
        return original(self, conn)

    monkeypatch.setattr(SqliteStorage, "_check_database_integrity", counting)
    guard = DatabaseIntegrityGuard()
    database_path = str(run_dir / "state.sqlite3")

    for _ in range(2):
        store = SqliteStorage(str(run_dir), create=False, integrity_guard=guard)
        try:
            assert store.read_artifact("probe.json") == {"value": 1}
        finally:
            store.close_all()
    assert len(calls) == 1
    assert guard.is_verified(database_path)

    guard.invalidate(database_path)
    store = SqliteStorage(str(run_dir), create=False, integrity_guard=guard)
    try:
        assert store.read_artifact("probe.json") == {"value": 1}
    finally:
        store.close_all()
    assert len(calls) == 2

    # Direct callers without a guard keep the conservative per-connection check.
    for _ in range(2):
        store = SqliteStorage(str(run_dir), create=False)
        try:
            assert store.read_artifact("probe.json") == {"value": 1}
        finally:
            store.close_all()
    assert len(calls) == 4


def test_guard_never_caches_a_failed_or_corrupt_database(tmp_path):
    run_dir = tmp_path / "corrupt"
    _make_database(run_dir)
    database = run_dir / "state.sqlite3"
    database.write_bytes(b"this file is not a sqlite database" * 128)
    guard = DatabaseIntegrityGuard()

    for _ in range(2):
        store = SqliteStorage(str(run_dir), create=False, integrity_guard=guard)
        with pytest.raises(WenyiError) as raised:
            store.read_artifact("probe.json")
        assert raised.value.code == "database_corrupt"
        assert not guard.is_verified(str(database))


def test_guard_detects_header_corruption_after_verification(tmp_path):
    run_dir = tmp_path / "replaced"
    _make_database(run_dir)
    guard = DatabaseIntegrityGuard()
    store = SqliteStorage(str(run_dir), create=False, integrity_guard=guard)
    try:
        assert store.read_artifact("probe.json") == {"value": 1}
    finally:
        store.close_all()
    assert guard.is_verified(str(run_dir / "state.sqlite3"))
    (run_dir / "state.sqlite3").write_bytes(b"not a sqlite database" * 256)

    replacement = SqliteStorage(str(run_dir), create=False, integrity_guard=guard)
    with pytest.raises(WenyiError) as raised:
        replacement.read_artifact("probe.json")
    assert raised.value.code == "database_corrupt"
    assert not guard.is_verified(str(run_dir / "state.sqlite3"))


def test_desktop_storage_scope_reuses_and_closes_connections(tmp_path, monkeypatch):
    backend, pid = _initialized_project(tmp_path)
    opened: list[str] = []
    checks: list[str] = []
    closed = 0
    original_open = SqliteStorage._open_connection
    original_check = SqliteStorage._check_database_integrity
    original_close_all = SqliteStorage.close_all

    def open_count(self):
        opened.append(self.database_path)
        return original_open(self)

    def check_count(self, conn):
        checks.append(self.database_path)
        return original_check(self, conn)

    def close_count(self):
        nonlocal closed
        closed += 1
        return original_close_all(self)

    monkeypatch.setattr(SqliteStorage, "_open_connection", open_count)
    monkeypatch.setattr(SqliteStorage, "_check_database_integrity", check_count)
    monkeypatch.setattr(SqliteStorage, "close_all", close_count)
    backend._integrity_guard.invalidate()
    opened.clear()
    checks.clear()

    with backend.storage_scope():
        first = backend.storage_for(pid, create=False)
        second = backend.storage_for(pid, create=False)
        assert first is second
        first.load_manifest()
        first.close()  # deferred until the scope exits
        assert first._connections
        assert len(opened) == 1 and len(checks) == 1
    assert closed >= 1
    assert not first._connections

    # The next request opens a new connection but reuses the verified path.
    with backend.storage_scope():
        third = backend.storage_for(pid, create=False)
        third.load_manifest()
    assert len(opened) == 2 and len(checks) == 1


def test_storage_scope_closes_connections_when_body_raises(tmp_path):
    backend, pid = _initialized_project(tmp_path)
    with pytest.raises(RuntimeError, match="boom"):
        with backend.storage_scope():
            store = backend.storage_for(pid, create=False)
            store.load_manifest()
            assert store._connections
            raise RuntimeError("boom")
    assert not store._connections


def test_desktop_storage_scope_enables_upgrade_on_reused_connection(tmp_path):
    backend, pid = _initialized_project(tmp_path)
    with backend.storage_scope():
        reader = backend.storage_for(pid, create=False)
        conn = reader._connection()
        conn.execute("DROP INDEX glossary_events_by_chapter")
        upgraded = backend.storage_for(pid, create=False, upgrade=True)
        assert upgraded is reader
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name='glossary_events_by_chapter'"
        ).fetchone()


def test_concurrent_storage_scopes_do_not_share_storage_instances(tmp_path):
    backend, pid = _initialized_project(tmp_path)
    barrier = Barrier(2)

    def use_scope():
        with backend.storage_scope():
            store = backend.storage_for(pid, create=False)
            store.load_manifest()
            barrier.wait(timeout=10)
            return id(store)

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = [
            future.result(timeout=30) for future in (pool.submit(use_scope), pool.submit(use_scope))
        ]
    assert len(set(ids)) == 2


def test_http_request_reuses_one_connection_and_closes_it(tmp_path, monkeypatch):
    backend, pid = _initialized_project(tmp_path)
    workspace = backend.workspace
    context = assemble_context(
        backend,
        CredentialStore(workspace),
        DesktopServices(backend),
        api_token="stage7-token",
    )
    opened: list[str] = []
    checks: list[str] = []
    closed = 0
    original_open = SqliteStorage._open_connection
    original_check = SqliteStorage._check_database_integrity
    original_close_all = SqliteStorage.close_all

    def open_count(self):
        opened.append(self.database_path)
        return original_open(self)

    def check_count(self, conn):
        checks.append(self.database_path)
        return original_check(self, conn)

    def close_count(self):
        nonlocal closed
        closed += 1
        return original_close_all(self)

    monkeypatch.setattr(SqliteStorage, "_open_connection", open_count)
    monkeypatch.setattr(SqliteStorage, "_check_database_integrity", check_count)
    monkeypatch.setattr(SqliteStorage, "close_all", close_count)
    backend._integrity_guard.invalidate()

    app = create_app(context=context)
    with TestClient(app, headers={"Authorization": "Bearer stage7-token"}) as client:
        backend._integrity_guard.invalidate()
        opened.clear()
        checks.clear()
        closed = 0
        first = client.get(f"/projects/{pid}")
        assert first.status_code == 200, first.text
        assert len(opened) == 1
        assert len(checks) == 1
        assert closed >= 1

        opened.clear()
        checks.clear()
        second = client.get(f"/projects/{pid}/chapters")
        assert second.status_code == 200, second.text
        assert len(opened) == 1
        assert len(checks) == 0
        assert closed >= 1
