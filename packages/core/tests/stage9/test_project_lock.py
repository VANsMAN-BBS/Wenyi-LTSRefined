"""P2: project writer locks, stale-record recovery and database lifecycle."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from wenyi_core.storage.project_lock import (
    PROJECT_LOCK_NAME,
    PROJECT_LOCK_OWNER_NAME,
    ProjectBusyError,
    ProjectDatabase,
    ProjectLock,
)
from wenyi_core.storage.sqlite import SqliteStorage

REPO_ROOT = Path(__file__).resolve().parents[4]


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        str(REPO_ROOT / path) for path in ("packages/core", "packages/cli", "packages/backend")
    )
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def test_project_lock_reports_owner_and_recovers_stale_record(tmp_path):
    project = tmp_path / "p1"
    project.mkdir()
    assert ProjectLock.inspect(project).status == "free"

    lock = ProjectLock(project, project_id="p1")
    owner = lock.acquire()
    assert owner is not None and owner.pid == os.getpid()
    state = ProjectLock.inspect(project)
    assert state.status == "held"
    assert state.occupied
    assert state.owner is not None and state.owner.project_id == "p1"
    assert state.owner_alive is True
    lock.release()
    assert ProjectLock.inspect(project).status == "free"
    assert not (project / PROJECT_LOCK_OWNER_NAME).exists()

    # A dead process leaves only diagnostic bytes, never ownership.
    (project / PROJECT_LOCK_OWNER_NAME).write_text(
        f'{{"pid": 999999, "host": "{socket.gethostname()}", '
        '"acquired_at": "2026-01-01T00:00:00+00:00", "project_id": "p1"}',
        encoding="utf-8",
    )
    assert ProjectLock.inspect(project).status == "stale"
    recovered = ProjectLock(project)
    recovered.acquire()
    assert ProjectLock.inspect(project).status == "held"
    recovered.release()


def test_project_lock_busy_message_names_holder_and_other_projects_do_not_block(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    hold = ProjectLock(first)
    hold.acquire()
    try:
        with pytest.raises(ProjectBusyError) as raised:
            ProjectLock(first).acquire(blocking=False)
        assert "process" in str(raised.value)
        assert str(os.getpid()) in str(raised.value)
        assert first.name in str(raised.value)

        with ProjectLock(second) as other:
            assert other.owner is not None
            assert ProjectLock.inspect(second).status == "held"
        assert ProjectLock.inspect(second).status == "free"
    finally:
        hold.release()


def test_crashed_process_releases_os_lock_and_next_owner_recovers(tmp_path):
    project = tmp_path / "crash"
    project.mkdir()
    script = """
import os, sys
from wenyi_core.storage.project_lock import ProjectLock
lock = ProjectLock(sys.argv[1], project_id="crash")
lock.acquire()
print("locked", flush=True)
os._exit(0)
"""
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", script, str(project)],
        cwd=REPO_ROOT,
        env=_env(),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "locked" in result.stdout
    state = ProjectLock.inspect(project)
    assert state.status == "stale"
    assert state.owner is not None and state.owner.project_id == "crash"
    with ProjectLock(project) as lock:
        assert lock.owner is not None and lock.owner.pid == os.getpid()
    assert ProjectLock.inspect(project).status == "free"


def test_sqlite_storage_run_lock_also_holds_project_writer_lock(tmp_path):
    store = SqliteStorage(str(tmp_path / "project"), create=True)
    project_dir = Path(store.run_dir)
    entered = threading.Event()
    stop = threading.Event()
    errors: list[BaseException] = []

    def hold_run_lock():
        try:
            with store.lock():
                entered.set()
                stop.wait(timeout=5)
        except BaseException as error:  # pragma: no cover - surfaced below
            errors.append(error)

    thread = threading.Thread(target=hold_run_lock)
    thread.start()
    try:
        assert entered.wait(timeout=5)
        assert (project_dir / PROJECT_LOCK_NAME).is_file()
        with pytest.raises(ProjectBusyError):
            ProjectLock(project_dir).acquire(blocking=False)
    finally:
        stop.set()
        thread.join(timeout=10)
    assert not errors
    assert ProjectLock.inspect(project_dir).status == "free"
    store.close_all()


def test_project_database_lifecycle_and_removal(tmp_path):
    project = tmp_path / "db-project"
    with ProjectDatabase(project, project_id="db-project") as database:
        storage = database.open(create=True, upgrade=True)
        storage.write_artifact("probe.json", {"value": 1})
        assert database.exists()
        with database.acquire_lock():
            assert ProjectLock.inspect(project).status == "held"
            database.close()
            database.remove_state()
        assert not database.exists()

    reopened = ProjectDatabase(project)
    try:
        with reopened.acquire_lock():
            assert reopened.open(create=True).read_artifact("probe.json") is None
            reopened.close()
            reopened.remove_state()
    finally:
        reopened.release_lock()
    assert ProjectLock.inspect(project).status == "free"
