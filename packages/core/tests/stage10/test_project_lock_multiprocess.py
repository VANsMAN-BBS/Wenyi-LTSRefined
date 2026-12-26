"""Stage 10 P0: real cross-process project lock and SQLite recovery verification."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from wenyi_core.models.document import Chapter, Document, Segment
from wenyi_core.storage.project_lock import (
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


def _make_project(directory: Path) -> SqliteStorage:
    directory.mkdir(parents=True, exist_ok=True)
    source = directory.parent / f"{directory.name}.txt"
    source.write_text("A source paragraph.\n", encoding="utf-8")
    store = SqliteStorage(str(directory), create=True)
    store.init_from_document(
        Document(
            title="Lock sample",
            source_path=str(source),
            fmt="text",
            source_lang="en",
            target_lang="zh",
            chapters=[
                Chapter(
                    index=0,
                    title="One",
                    segments=[Segment(index=0, source="A source paragraph.", target="初始译文")],
                )
            ],
        )
    )
    store.close_all()
    return store


def _spawn_holder(directory: Path, *, lock_kind: str = "storage"):
    script = """
import sys
from wenyi_core.storage.sqlite import SqliteStorage
from wenyi_core.storage.project_lock import ProjectLock
kind = sys.argv[2]
directory = sys.argv[1]
if kind == "storage":
    store = SqliteStorage(directory, create=False)
    with store.lock(blocking=False):
        print("locked", flush=True)
        sys.stdin.read(1)
    store.close_all()
else:
    with ProjectLock(directory):
        print("locked", flush=True)
        sys.stdin.read(1)
"""
    process = subprocess.Popen(
        [sys.executable, "-X", "utf8", "-c", script, str(directory), lock_kind],
        cwd=REPO_ROOT,
        env=_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    ready = process.stdout.readline().strip()
    assert ready == "locked", process.stderr.read() if process.stderr else ready
    return process


def _finish(process: subprocess.Popen) -> None:
    stdout, stderr = process.communicate(input="\n", timeout=30)
    assert process.returncode == 0, f"{stdout}\n{stderr}"


def test_other_process_is_rejected_then_allowed_after_release(tmp_path):
    project = tmp_path / "project"
    _make_project(project)
    holder = _spawn_holder(project, lock_kind="storage")
    try:
        with pytest.raises(ProjectBusyError) as raised:
            ProjectLock(project).acquire(blocking=False)
        state = ProjectLock.inspect(project)
        assert state.status == "held" and state.owner is not None
        assert state.owner.pid != os.getpid()
        assert str(state.owner.pid) in str(raised.value)
        with pytest.raises(ProjectBusyError):
            store = SqliteStorage(str(project), create=False)
            try:
                with store.lock(blocking=False):
                    pass
            finally:
                store.close_all()
    finally:
        _finish(holder)
    with ProjectLock(project):
        pass
    assert ProjectLock.inspect(project).status == "free"


def test_killed_process_releases_os_lock_and_preserves_committed_data(tmp_path):
    project = tmp_path / "crash-project"
    _make_project(project)
    script = """
import os, sys
from wenyi_core.storage.sqlite import SqliteStorage
directory = sys.argv[1]
store = SqliteStorage(directory, create=False)
with store.lock():
    chapter = store.load_chapter(0)
    chapter.segments[0].target = "崩溃前已落盘"
    store.save_chapter(chapter)
    print("committed", flush=True)
    os._exit(9)
"""
    process = subprocess.Popen(
        [sys.executable, "-X", "utf8", "-c", script, str(project)],
        cwd=REPO_ROOT,
        env=_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    assert process.stdout.readline().strip() == "committed"
    process.wait(timeout=30)
    assert process.returncode == 9
    # OS lock is gone, but the diagnostic record is left as stale until claimed.
    assert ProjectLock.inspect(project).status == "stale"
    with ProjectLock(project) as lock:
        assert lock.owner is not None and lock.owner.pid == os.getpid()
    assert ProjectLock.inspect(project).status == "free"
    store = SqliteStorage(str(project), create=False)
    try:
        assert store.load_chapter(0).segments[0].target == "崩溃前已落盘"
    finally:
        store.close_all()


def test_uncommitted_transaction_is_rolled_back_after_forced_exit(tmp_path):
    project = tmp_path / "uncommitted"
    _make_project(project)
    script = """
import os, sqlite3, sys
from pathlib import Path
from wenyi_core.storage.project_lock import ProjectLock
directory = Path(sys.argv[1])
with ProjectLock(directory, project_id="uncommitted"):
    conn = sqlite3.connect(str(directory / "state.sqlite3"), isolation_level=None)
    conn.execute("BEGIN IMMEDIATE")
    raw = conn.execute("SELECT value FROM artifacts WHERE key='chapters/ch0.json'").fetchone()[0]
    payload = __import__('json').loads(raw)
    payload['segments'][0]['target'] = '未提交'
    conn.execute("UPDATE artifacts SET value=? WHERE key='chapters/ch0.json'", (__import__('json').dumps(payload, ensure_ascii=False),))
    print("uncommitted", flush=True)
    os._exit(7)
"""
    process = subprocess.Popen(
        [sys.executable, "-X", "utf8", "-c", script, str(project)],
        cwd=REPO_ROOT,
        env=_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    assert process.stdout.readline().strip() == "uncommitted"
    process.wait(timeout=30)
    assert process.returncode == 7
    assert ProjectLock.inspect(project).status == "stale"
    with ProjectLock(project):
        store = SqliteStorage(str(project), create=False)
        try:
            assert store.load_chapter(0).segments[0].target == "初始译文"
        finally:
            store.close_all()


def test_different_projects_hold_locks_simultaneously(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    _make_project(first)
    _make_project(second)
    one = _spawn_holder(first, lock_kind="project")
    two = _spawn_holder(second, lock_kind="project")
    try:
        assert ProjectLock.inspect(first).status == "held"
        assert ProjectLock.inspect(second).status == "held"
        assert ProjectLock.inspect(first).owner is not None
        assert ProjectLock.inspect(second).owner is not None
    finally:
        _finish(one)
        _finish(two)


def test_corrupt_owner_and_pid_reuse_cannot_steal_a_valid_lock(tmp_path):
    project = tmp_path / "owner-diagnostics"
    _make_project(project)
    holder = _spawn_holder(project, lock_kind="project")
    try:
        owner_path = project / PROJECT_LOCK_OWNER_NAME
        owner_path.write_text("{not valid json", encoding="utf-8")
        state = ProjectLock.inspect(project)
        assert state.status == "held" and state.owner is None
        with pytest.raises(ProjectBusyError):
            ProjectLock(project).acquire(blocking=False)
        # A reused/live-looking PID record still cannot override the OS lock.
        owner_path.write_text(
            json.dumps(
                {
                    "pid": os.getpid(),
                    "host": __import__("socket").gethostname(),
                    "acquired_at": "2020-01-01T00:00:00+00:00",
                    "project_id": "project",
                }
            ),
            encoding="utf-8",
        )
        with pytest.raises(ProjectBusyError):
            ProjectLock(project).acquire(blocking=False)
    finally:
        _finish(holder)
    # The child normally released and removed its diagnostic record.
    assert ProjectLock.inspect(project).status == "free"
    with ProjectLock(project):
        assert ProjectLock.inspect(project).status == "held"


def test_project_database_releases_lock_when_open_fails(tmp_path):
    project = tmp_path / "broken-db"
    project.mkdir()
    (project / "state.sqlite3").write_bytes(b"not a valid sqlite database" * 64)
    with pytest.raises(Exception):
        with ProjectDatabase(project, project_id="broken-db") as database:
            database.acquire_lock()
            storage = database.open(create=False)
            storage.read_artifact("manifest.json")
    assert ProjectLock.inspect(project).status == "free"
