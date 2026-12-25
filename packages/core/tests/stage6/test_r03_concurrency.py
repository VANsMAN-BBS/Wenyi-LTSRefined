"""Stage 6 R-03: continuous book lock and optimistic chapter write protection."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from wenyi_core.errors import ChapterWriteConflict
from wenyi_core.llm.providers.fake import FakeClient
from wenyi_core.models.document import Chapter, Segment
from wenyi_core.pipeline.orchestrator import Orchestrator
from wenyi_core.storage.file import FileStorage
from wenyi_core.storage.optimistic import chapter_digest, save_chapter_if_unchanged
from wenyi_core.storage.sqlite import SqliteStorage

from tests.pipeline_fixtures import fake_pipeline_config


def _make_store(backend: str, root):
    return (
        FileStorage(str(root / "state"))
        if backend == "file"
        else SqliteStorage(str(root / "state"))
    )


def _close(store):
    if isinstance(store, SqliteStorage):
        store.close_all()
    else:
        store.close()


def test_run_steps_holds_one_lock_across_translate_and_remaining_steps(tmp_path, monkeypatch):
    config = fake_pipeline_config(str(tmp_path / "state"))
    orchestrator = Orchestrator(config)
    store = SqliteStorage(str(tmp_path / "state" / "book"))
    other = SqliteStorage(store.run_dir)
    events: list[str] = []

    monkeypatch.setattr(orchestrator._preparation, "prepare", lambda *args, **kwargs: store)

    def locked_run_locked(storage, *, only_chapter, progress):
        with pytest.raises(BlockingIOError):
            with other.lock(blocking=False):
                pass
        events.append("translate")
        return storage

    def locked_finish(storage, **kwargs):
        with pytest.raises(BlockingIOError):
            with other.lock(blocking=False):
                pass
        events.append("assemble")
        return {"store": storage, "output": None, "outputs": []}

    monkeypatch.setattr(orchestrator, "_run_locked", locked_run_locked)
    monkeypatch.setattr(orchestrator, "_finish_steps_locked", locked_finish)
    try:
        result = orchestrator.run_steps("unused.txt", {"translate", "assemble"})
    finally:
        store.close_all()
        other.close_all()
    assert result["store"] is store
    assert events == ["translate", "assemble"]
    # After the single scope exits, another owner can enter without a gap lock.
    with SqliteStorage(str(tmp_path / "state" / "book")).lock(blocking=True):
        pass


@pytest.mark.parametrize("backend", ["file", "sqlite"])
def test_optimistic_save_rejects_stale_writer_and_preserves_newer_chapter(tmp_path, backend):
    store = _make_store(backend, tmp_path / f"stale-{backend}")
    try:
        store.save_chapter(
            Chapter(index=0, segments=[Segment(index=0, source="source", target="v1")])
        )
        baseline = chapter_digest(store.load_chapter(0))
        first = store.load_chapter(0)
        stale = store.load_chapter(0)
        first.segments[0].target = "v2-newer"
        saved = save_chapter_if_unchanged(store, first, baseline)
        stale.segments[0].target = "stale-old-job"
        with pytest.raises(ChapterWriteConflict):
            save_chapter_if_unchanged(store, stale, baseline)
        current = store.load_chapter(0)
        assert current.text_segments[0].target == "v2-newer"
        assert chapter_digest(current) == saved
    finally:
        _close(store)


@pytest.mark.parametrize("backend", ["file", "sqlite"])
def test_optimistic_save_retry_after_conflict_succeeds_when_reloaded(tmp_path, backend):
    store = _make_store(backend, tmp_path / f"retry-{backend}")
    try:
        store.save_chapter(
            Chapter(index=0, segments=[Segment(index=0, source="source", target="v1")])
        )
        baseline = chapter_digest(store.load_chapter(0))
        newer = store.load_chapter(0)
        newer.segments[0].target = "v2"
        save_chapter_if_unchanged(store, newer, baseline)

        reloaded = store.load_chapter(0)
        reloaded_base = chapter_digest(reloaded)
        reloaded.segments[0].target = "v3"
        save_chapter_if_unchanged(store, reloaded, reloaded_base)
        assert store.load_chapter(0).text_segments[0].target == "v3"
    finally:
        _close(store)


@pytest.mark.parametrize("backend", ["file", "sqlite"])
def test_optimistic_save_failure_leaves_previous_chapter_intact(tmp_path, backend, monkeypatch):
    store = _make_store(backend, tmp_path / f"fail-{backend}")
    try:
        store.save_chapter(
            Chapter(index=0, segments=[Segment(index=0, source="source", target="v1")])
        )
        baseline = chapter_digest(store.load_chapter(0))
        candidate = store.load_chapter(0)
        candidate.segments[0].target = "v2"
        monkeypatch.setattr(
            store, "save_chapter", lambda *a, **k: (_ for _ in ()).throw(OSError("disk"))
        )
        with pytest.raises(OSError, match="disk"):
            save_chapter_if_unchanged(store, candidate, baseline)
        assert store.load_chapter(0).text_segments[0].target == "v1"
    finally:
        _close(store)


def test_translation_does_not_overwrite_manual_edit_committed_during_model_call(tmp_path):
    config = fake_pipeline_config(str(tmp_path / "state"))
    config.pipeline.polish = False
    config.pipeline.annotation_alignment = False
    config.pipeline.glossary_note_workers = False
    store = FileStorage(str(tmp_path / "state" / "book"))
    store.save_chapter(Chapter(index=0, segments=[Segment(index=0, source="ああ")]))
    store.save_manifest(
        {
            "title": "Synthetic",
            "fmt": "txt",
            "source_sha256": "a" * 64,
            "source_lang": "ja",
            "target_lang": "zh",
            "chapters": [{"index": 0, "title": "", "status": "pending"}],
        }
    )
    concurrent_edits = {"count": 0}

    def handler(messages, operation, json_mode):
        if operation == "translation.body":
            # A direct state writer (e.g. recovery/manual tooling) commits a newer
            # chapter while the model call is in flight without holding the book lock.
            other = FileStorage(store.run_dir)
            try:
                chapter = other.load_chapter(0)
                chapter.segments[0].target = "人工版本"
                other.save_chapter(chapter)
                concurrent_edits["count"] += 1
            finally:
                other.close()
            return json.dumps({"translations": ["模型版本"]}, ensure_ascii=False)
        return json.dumps({"terms": []}, ensure_ascii=False)

    orchestrator = Orchestrator(config, client=FakeClient(handler=handler))
    try:
        with pytest.raises(ChapterWriteConflict):
            orchestrator._translation.translate_chapter(
                0,
                store,
                store,
                "",
                translation_history={},
                source_corpus="ああ",
                annotation_context_registry=None,
            )
        assert concurrent_edits["count"] == 1
        chapter = store.load_chapter(0)
        assert chapter.text_segments[0].target == "人工版本"
        assert store.load_manifest()["chapters"][0]["status"] == "pending"
        assert store.list_events(event_type="batch_translated") == []
    finally:
        store.close()


def test_different_chapters_can_be_saved_independently(tmp_path):
    for backend in ("file", "sqlite"):
        store = _make_store(backend, tmp_path / f"chapters-{backend}")
        try:
            for ci in (0, 1):
                store.save_chapter(
                    Chapter(index=ci, segments=[Segment(index=0, source="s", target="old")])
                )
            bases = {ci: chapter_digest(store.load_chapter(ci)) for ci in (0, 1)}
            candidates = {ci: store.load_chapter(ci) for ci in (0, 1)}
            for ci in (0, 1):
                candidates[ci].segments[0].target = f"new-{ci}"

            def save(ci: int) -> str:
                return save_chapter_if_unchanged(store, candidates[ci], bases[ci])

            with ThreadPoolExecutor(max_workers=2) as pool:
                saves = list(pool.map(save, (0, 1)))
            assert len(saves) == 2
            assert store.load_chapter(0).text_segments[0].target == "new-0"
            assert store.load_chapter(1).text_segments[0].target == "new-1"
        finally:
            _close(store)
