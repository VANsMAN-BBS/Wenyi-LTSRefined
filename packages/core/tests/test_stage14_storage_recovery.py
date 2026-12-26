"""Stage 14 persistence rollback, WAL crash recovery and optimistic-write tests."""

from __future__ import annotations

import os
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from wenyi_core.errors import ChapterWriteConflict
from wenyi_core.models.document import Chapter, Segment
from wenyi_core.storage.file import FileStorage
from wenyi_core.storage.optimistic import chapter_digest, save_chapter_if_unchanged
from wenyi_core.storage.sqlite import SqliteStorage

from .http_provider_fixture import (
    ProviderHTTPServer,
    completion,
    json_response,
    make_client,
)

MESSAGES = [{"role": "user", "content": "Hi"}]


def _chapter(index: int = 0, target: str | None = None) -> Chapter:
    return Chapter(
        index=index,
        title="Chapter",
        segments=[Segment(index=0, source="Source paragraph.", target=target)],
        meta={"source_digest": "a" * 64},
    )


def test_sqlite_nested_checkpoint_rollback_preserves_previous_committed_state(tmp_path):
    store = SqliteStorage(str(tmp_path / "run"))
    try:
        store.save_chapters([_chapter(target="first")])
        with pytest.raises(RuntimeError, match="injected write failure"):
            with store.state_lock():
                store.save_chapters([_chapter(target="uncommitted")])
                store.log_event("checkpoint_probe", value="uncommitted")
                raise RuntimeError("injected write failure")
        assert store.load_chapter(0).text_segments[0].target == "first"
        assert not store.list_events(event_type="checkpoint_probe")
    finally:
        store.close_all()
    with closing(SqliteStorage(str(tmp_path / "run"), create=False)) as reopened:
        assert reopened.load_chapter(0).text_segments[0].target == "first"
        connection = reopened._connection()
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_wal_abrupt_process_exit_recovers_last_committed_checkpoint(tmp_path):
    run_dir = tmp_path / "run"
    store = SqliteStorage(str(run_dir))
    try:
        store.write_artifact("checkpoint.json", {"version": 1})
        store.write_artifact("checkpoint.json", {"version": 2})
    finally:
        store.close_all()
    child = (
        "import os\n"
        "from wenyi_core.storage.sqlite import SqliteStorage\n"
        "store = SqliteStorage(os.environ['RUN_DIR'], create=False)\n"
        "with store.state_lock():\n"
        "    store.write_artifact('checkpoint.json', {'version': 3})\n"
        "    os._exit(23)\n"
    )
    env = dict(os.environ)
    core = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = core + os.pathsep + env.get("PYTHONPATH", "")
    env["RUN_DIR"] = str(run_dir)
    env["PYTHONUTF8"] = "1"
    result = subprocess.run([sys.executable, "-c", child], env=env, capture_output=True, text=True)
    assert result.returncode == 23
    with closing(SqliteStorage(str(run_dir), create=False)) as reopened:
        assert reopened.read_artifact("checkpoint.json") == {"version": 2}
        connection = reopened._connection()
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_optimistic_chapter_writer_cannot_overwrite_newer_translation(tmp_path):
    first = SqliteStorage(str(tmp_path / "run"))
    second = SqliteStorage(str(tmp_path / "run"))
    try:
        first.save_chapters([_chapter(target="initial")])
        stale = first.load_chapter(0)
        current = second.load_chapter(0)
        stale_digest = chapter_digest(stale)
        current.text_segments[0].target = "newer"
        second.save_chapters([current])
        stale.text_segments[0].target = "stale overwrite"
        with pytest.raises(ChapterWriteConflict):
            save_chapter_if_unchanged(first, stale, stale_digest)
        assert second.load_chapter(0).text_segments[0].target == "newer"
    finally:
        first.close_all()
        second.close_all()


def test_n20_disk_failure_after_completed_response_keeps_old_checkpoint(tmp_path, monkeypatch):
    def behavior(handler, body):
        json_response(handler, completion("new translation"))

    with ProviderHTTPServer(behavior) as server:
        client = make_client(server.base_url)
        translated = client.complete(MESSAGES, operation="translation.body")
    assert translated == "new translation"

    store = FileStorage(str(tmp_path / "run"))
    store.write_artifact("checkpoint.json", {"target": "old", "version": 1})
    real_replace = os.replace
    failed = [False]

    def fail_once(source, target):
        if not failed[0] and os.path.basename(str(target)) == "checkpoint.json":
            failed[0] = True
            raise OSError(28, "No space left on device (injected)")
        return real_replace(source, target)

    monkeypatch.setattr("wenyi_core.files.atomic_write.os.replace", fail_once)
    with pytest.raises(OSError):
        store.write_artifact("checkpoint.json", {"target": translated, "version": 2})
    assert failed[0]
    assert store.read_artifact("checkpoint.json") == {"target": "old", "version": 1}
    assert not list((tmp_path / "run").rglob(".wenyi-*.tmp"))
    # A later write after the transient disk failure succeeds without losing history.
    store.write_artifact("checkpoint.json", {"target": translated, "version": 2})
    assert store.read_artifact("checkpoint.json") == {"target": translated, "version": 2}
