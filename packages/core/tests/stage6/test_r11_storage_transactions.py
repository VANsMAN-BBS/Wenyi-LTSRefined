"""Stage 6 R-11: File and SQLite state_lock transaction semantics."""

from __future__ import annotations

import pytest
from wenyi_core.models.document import Chapter, Segment
from wenyi_core.storage.file import FileStorage
from wenyi_core.storage.sqlite import SqliteStorage


@pytest.fixture(params=["file", "sqlite"])
def store(request, tmp_path):
    storage = (
        FileStorage(str(tmp_path / "state"))
        if request.param == "file"
        else SqliteStorage(str(tmp_path / "state"))
    )
    yield storage
    if isinstance(storage, SqliteStorage):
        storage.close_all()
    else:
        storage.close()


def _seed_chapter(store):
    store.save_chapter(Chapter(index=0, segments=[Segment(index=0, source="source", target="old")]))
    store.save_manifest(
        {
            "title": "Synthetic",
            "fmt": "txt",
            "source_sha256": "a" * 64,
            "source_lang": "en",
            "target_lang": "zh",
            "chapters": [{"index": 0, "title": "", "status": "pending"}],
        }
    )


def test_nested_success_commits_both_scopes(store):
    with store.state_lock():
        store.write_artifact("lock/outer.json", {"stage": "outer"})
        with store.state_lock():
            store.write_artifact("lock/inner.json", {"stage": "inner"})
    assert store.read_artifact("lock/outer.json") == {"stage": "outer"}
    assert store.read_artifact("lock/inner.json") == {"stage": "inner"}


def test_inner_failure_rolls_back_inner_and_outer_continues(store):
    store.write_artifact("lock/inner.json", {"stage": "before"})
    with store.state_lock():
        store.write_artifact("lock/outer.json", {"stage": "kept"})
        with pytest.raises(RuntimeError, match="inner failed"):
            with store.state_lock():
                store.write_artifact("lock/inner.json", {"stage": "inner-write"})
                raise RuntimeError("inner failed")
        assert store.read_artifact("lock/inner.json") == {"stage": "before"}
    assert store.read_artifact("lock/inner.json") == {"stage": "before"}
    assert store.read_artifact("lock/outer.json") == {"stage": "kept"}


def test_outer_failure_rolls_back_nested_committed_and_partial_writes(store):
    store.write_artifact("lock/existing.json", {"stage": "before"})
    with pytest.raises(RuntimeError, match="outer failed"):
        with store.state_lock():
            with store.state_lock():
                store.write_artifact("lock/existing.json", {"stage": "inner-updated"})
                store.write_artifact("lock/nested-new.json", {"stage": "nested"})
            store.write_artifact("lock/outer-new.json", {"stage": "outer"})
            raise RuntimeError("outer failed")
    assert store.read_artifact("lock/existing.json") == {"stage": "before"}
    assert store.read_artifact("lock/nested-new.json") is None
    assert store.read_artifact("lock/outer-new.json") is None


def test_delete_and_event_append_are_rolled_back(store):
    store.write_artifact("lock/existing.json", {"stage": "before"})
    store.log_event("seed_event", value=1)
    with pytest.raises(RuntimeError):
        with store.state_lock():
            store.delete_artifact("lock/existing.json")
            store.log_event("transient_event", value=2)
            raise RuntimeError("rollback delete/log")
    assert store.read_artifact("lock/existing.json") == {"stage": "before"}
    assert [row["event"] for row in store.list_events()] == ["seed_event"]


def test_save_chapter_and_manifest_rollback_together(store):
    _seed_chapter(store)
    with pytest.raises(RuntimeError):
        with store.state_lock():
            store.save_chapter(
                Chapter(index=0, segments=[Segment(index=0, source="source", target="new")])
            )
            manifest = store.load_manifest()
            manifest["title"] = "Changed"
            store.save_manifest(manifest)
            raise RuntimeError("rollback chapter save")
    chapter = store.load_chapter(0)
    assert chapter.text_segments[0].target == "old"
    assert store.load_manifest()["title"] == "Synthetic"


def test_save_chapter_with_status_keeps_documented_publication_contract(store):
    """Generic state transactions exclude the formal chapter publication protocol.

    SqliteStorage rolls it back with its enclosing transaction. FileStorage publishes
    through its own redo journal: success leaves both images committed; a mid-publish
    failure leaves the journal for the next recovery pass (covered by existing
    file-storage tests).
    """
    _seed_chapter(store)
    with pytest.raises(RuntimeError):
        with store.state_lock():
            store.save_chapter_with_status(
                Chapter(index=0, segments=[Segment(index=0, source="source", target="new")]),
                "done",
            )
            raise RuntimeError("after publication")
    chapter = store.load_chapter(0)
    if isinstance(store, SqliteStorage):
        assert chapter.text_segments[0].target == "old"
        assert store.load_manifest()["chapters"][0]["status"] == "pending"
    else:
        assert chapter.text_segments[0].target == "new"
        assert store.load_manifest()["chapters"][0]["status"] == "done"
    assert store.read_artifact(".chapter-publication.json") is None


def test_base_exception_rolls_back_and_retry_succeeds(store):
    class SimulatedInterrupt(BaseException):
        pass

    with pytest.raises(SimulatedInterrupt):
        with store.state_lock():
            store.write_artifact("lock/value.json", {"attempt": 1})
            raise SimulatedInterrupt()
    assert store.read_artifact("lock/value.json") is None
    with store.state_lock():
        store.write_artifact("lock/value.json", {"attempt": 2})
    assert store.read_artifact("lock/value.json") == {"attempt": 2}


def test_file_and_sqlite_final_state_matches_for_business_sequence(tmp_path):
    states = []
    for backend in ("file", "sqlite"):
        store = (
            FileStorage(str(tmp_path / "file"))
            if backend == "file"
            else SqliteStorage(str(tmp_path / "sqlite"))
        )
        try:
            _seed_chapter(store)
            with store.state_lock():
                store.write_artifact("lock/outer.json", {"v": 1})
                try:
                    with store.state_lock():
                        store.write_artifact("lock/inner.json", {"v": 2})
                        store.save_chapter(
                            Chapter(
                                index=0,
                                segments=[Segment(index=0, source="source", target="bad")],
                            )
                        )
                        raise RuntimeError("nested")
                except RuntimeError:
                    pass
                store.write_artifact("lock/keeping.json", {"v": 3})
            with pytest.raises(RuntimeError):
                with store.state_lock():
                    store.write_artifact("lock/keeping.json", {"v": 99})
                    store.log_event("rolled_back", value=1)
                    raise RuntimeError("outer")
            states.append(
                {
                    "outer": store.read_artifact("lock/outer.json"),
                    "inner": store.read_artifact("lock/inner.json"),
                    "keeping": store.read_artifact("lock/keeping.json"),
                    "target": store.load_chapter(0).text_segments[0].target,
                    "events": [event["event"] for event in store.list_events()],
                }
            )
        finally:
            if isinstance(store, SqliteStorage):
                store.close_all()
            else:
                store.close()
    assert states[0] == states[1]
    assert states[0] == {
        "outer": {"v": 1},
        "inner": None,
        "keeping": {"v": 3},
        "target": "old",
        "events": [],
    }
