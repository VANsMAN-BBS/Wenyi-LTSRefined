"""PB-02/PB-03: batch Review chapter reads and bounded API payload projections."""

from __future__ import annotations

from pathlib import Path

from wenyi_core.models.document import Chapter, Document, Segment
from wenyi_core.review.presentation import review_items
from wenyi_core.storage.sqlite import SqliteStorage


def _store(tmp_path: Path) -> SqliteStorage:
    source = tmp_path / "source.epub"
    source.write_bytes(b"placeholder")
    store = SqliteStorage(str(tmp_path / "run"), create=True)
    store.init_from_document(
        Document(
            title="Review batch",
            source_path=str(source),
            fmt="epub",
            source_lang="en",
            target_lang="zh",
            chapters=[
                Chapter(
                    index=index,
                    title=f"Chapter {index}",
                    segments=[
                        Segment(index=0, source=f"Source {index}", target=f"Target {index}"),
                        Segment(index=1, source=f"Second {index}", target=f"第二 {index}"),
                    ],
                )
                for index in (0, 1, 2)
            ],
        )
    )
    return store


def test_load_chapters_matches_single_reads_with_one_manifest(tmp_path, monkeypatch):
    store = _store(tmp_path)
    try:
        manifest_reads = 0
        original = store.read_artifact

        def counting(key: str):
            nonlocal manifest_reads
            if key == "manifest.json":
                manifest_reads += 1
            return original(key)

        monkeypatch.setattr(store, "read_artifact", counting)
        loaded = store.load_chapters([2, 0, 2])
        assert manifest_reads == 1
        assert set(loaded) == {0, 2}
        assert loaded[2].segments[1].source == "Second 2"
        assert loaded[2].segments[1].target == "第二 2"
        assert store.load_chapter(0).segments[0].target == "Target 0"
    finally:
        store.close_all()


def test_review_items_reads_manifest_once_for_many_chapters(tmp_path, monkeypatch):
    store = _store(tmp_path)
    try:
        store.write_artifact(
            "reviews/review-a/rounds/final/unresolved_issues.json",
            [
                {
                    "issue_key": "a",
                    "chapter": 0,
                    "index": 0,
                    "evidence_refs": ["ch0:text0:seg0", "ch2:text1:seg1"],
                },
                {
                    "issue_key": "b",
                    "chapter": 1,
                    "index": 1,
                    "evidence_refs": ["ch1:text0:seg0"],
                },
            ],
        )
        result = {
            "issues": [
                {
                    "issue_key": "a",
                    "chapter": 0,
                    "index": 0,
                    "detail": "First issue",
                    "evidence_refs": ["ch0:text0:seg0", "ch2:text1:seg1"],
                },
                {
                    "issue_key": "b",
                    "chapter": 1,
                    "index": 1,
                    "detail": "Second issue",
                },
            ],
            "changes": [{"chapter": 2, "index": 1, "suggested_target": "Draft"}],
        }
        autofix = {
            "records": [
                {
                    "record_id": "fix-a",
                    "issue_keys": ["a"],
                    "chapter": 0,
                    "index": 0,
                    "status": "applied",
                    "before": "Before",
                    "after": "After",
                    "evidence_refs": ["ch0:text1:seg1"],
                }
            ]
        }
        manifest_reads = 0
        original = store.read_artifact

        def counting(key: str):
            nonlocal manifest_reads
            if key == "manifest.json":
                manifest_reads += 1
            return original(key)

        monkeypatch.setattr(store, "read_artifact", counting)
        rows = review_items(store, "review-a", result, autofix)
        assert manifest_reads == 1
        assert [row["id"] for row in rows] == ["issue:a", "issue:b", "change:0"]
        assert rows[0]["location"]["current_target"] == "Target 0"
        assert {item["chapter"] for item in rows[0]["evidence"]} >= {0, 2}
        assert any(
            item["chapter"] == 2 and item["segment_index"] == 1 for item in rows[0]["evidence"]
        )
        assert rows[1]["location"]["source"] == "Second 1"
        assert rows[2]["location"]["current_target"] == "第二 2"
        assert rows[0]["publications"][0]["after"] == "After"
    finally:
        store.close_all()


def test_review_api_projection_removes_duplicate_result_blobs():
    from wenyi_backend.routers.review import _run_detail, _run_summary

    full = {
        "id": "review-a",
        "review_id": "review-a",
        "status": "completed",
        "created_at": "2026-01-01T00:00:00Z",
        "summary": {"issue_count": 1},
        "issues": [{"detail": "heavy"}],
        "changes": [{"suggested_target": "heavy"}],
        "autofix": {
            "status": "completed",
            "enabled": True,
            "index": {"records": [{"heavy": True}], "locations": [{"heavy": True}]},
            "records": [{"heavy": True}],
        },
        "result": {
            "review_id": "review-a",
            "status": "completed",
            "workflow_run_id": "run-1",
            "issues": [{"detail": "heavy"}],
            "changes": [{"suggested_target": "heavy"}],
            "autofix": {"records": [{"heavy": True}]},
            "summary": {"issue_count": 1},
        },
        "items": [{"id": "issue:a", "kind": "issue", "status": "pending"}],
    }
    summary = _run_summary(full)
    assert set(summary) == {"id", "review_id", "status", "created_at", "summary"}
    detail = _run_detail(full)
    assert detail["items"] == full["items"]
    assert detail["result"]["workflow_run_id"] == "run-1"
    assert "issues" not in detail["result"] and "changes" not in detail["result"]
    assert "autofix" not in detail["result"]
    assert detail["autofix"] == {"status": "completed", "enabled": True}
    assert "index" not in detail["autofix"] and "records" not in detail["autofix"]
