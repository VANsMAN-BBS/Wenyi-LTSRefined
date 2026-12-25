"""Stage 6 R-05: export cancellation propagation, cleanup and publish safety."""

from __future__ import annotations

import asyncio
import threading
from contextlib import nullcontext

import pytest
from wenyi_backend.execution import exporting
from wenyi_backend.execution.contracts import ExportRequest
from wenyi_backend.execution.exporting import (
    ExportCancelled,
    ExportDependencies,
    execute,
    run,
)


class _FakeStorage:
    def export_lock(self, export_id: int):
        return nullcontext()

    def close(self) -> None:
        pass


class _FakeExports:
    def __init__(self) -> None:
        self.events: list[tuple] = []

    def claim_export(self, pid: str, export_id: int, *, job_id):
        self.events.append(("claim", export_id, job_id))
        return True

    def fail_export(self, pid: str, export_id: int, error: str, *, job_id):
        self.events.append(("fail", export_id, error))
        return True

    def publish_export(self, pid: str, export_id: int, output: str, *, job_id=None):
        self.events.append(("publish", export_id, output))

    @property
    def published(self) -> bool:
        return any(event[0] == "publish" for event in self.events)


def _request(export_id: int = 1) -> ExportRequest:
    return ExportRequest(project_id="p1", export_id=export_id, run_id=None, options={})


def _deps(tmp_path, exports, render, private: str | None = None) -> ExportDependencies:
    return ExportDependencies(
        jobs=None,
        storage_for=lambda pid: _FakeStorage(),
        render=render,
        exports=exports,
        private_dir=(lambda req: private) if private is not None else None,
    )


def test_render_failure_records_failure_and_removes_only_private_directory(tmp_path):
    private = tmp_path / "exports" / "1"
    formal = tmp_path / "exports" / "0" / "formal.epub"
    formal.parent.mkdir(parents=True)
    formal.write_text("existing formal export", encoding="utf-8")
    exports = _FakeExports()

    def render(req):
        private.mkdir(parents=True, exist_ok=True)
        (private / "partial.epub").write_text("partial", encoding="utf-8")
        raise RuntimeError("render failed")

    deps = _deps(tmp_path, exports, render, private=str(private))
    with pytest.raises(RuntimeError, match="render failed"):
        execute(_request(), deps)
    assert exports.events == [
        ("claim", 1, None),
        ("fail", 1, "render failed"),
    ]
    assert not private.exists()
    assert formal.read_text(encoding="utf-8") == "existing formal export"


def test_successful_render_is_published_and_private_output_is_kept(tmp_path):
    private = tmp_path / "exports" / "1"
    exports = _FakeExports()

    def render(req):
        private.mkdir(parents=True, exist_ok=True)
        out = private / "book.epub"
        out.write_text("complete", encoding="utf-8")
        return str(out)

    deps = _deps(tmp_path, exports, render, private=str(private))
    assert execute(_request(), deps) == 1
    assert exports.events == [("claim", 1, None), ("publish", 1, str(private / "book.epub"))]
    assert (private / "book.epub").read_text(encoding="utf-8") == "complete"


def test_cleanup_guard_refuses_directory_outside_exports_parent(tmp_path):
    outside = tmp_path / "important" / "1"
    exports = _FakeExports()

    def render(req):
        outside.mkdir(parents=True, exist_ok=True)
        (outside / "keep.txt").write_text("do not delete", encoding="utf-8")
        raise RuntimeError("failed safely")

    deps = _deps(tmp_path, exports, render, private=str(outside))
    with pytest.raises(RuntimeError, match="failed safely"):
        execute(_request(), deps)
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "do not delete"


def test_cancel_during_render_waits_for_execution_and_never_publishes(tmp_path):
    private = tmp_path / "exports" / "1"
    exports = _FakeExports()
    started = threading.Event()
    release = threading.Event()

    def render(req):
        private.mkdir(parents=True, exist_ok=True)
        (private / "partial.epub").write_text("partial", encoding="utf-8")
        started.set()
        assert release.wait(5)
        # Deliberately ignore cancellation and return a completed temp file: execute()
        # must still re-check cancellation before publication.
        (private / "book.epub").write_text("complete-but-cancelled", encoding="utf-8")
        return str(private / "book.epub")

    deps = _deps(tmp_path, exports, render, private=str(private))

    async def scenario():
        task = asyncio.create_task(run(_request(), deps))
        assert await asyncio.to_thread(started.wait, 5)
        task.cancel()
        await asyncio.sleep(0.05)
        assert not exports.published
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert not exports.published
    assert ("fail", 1, "Export cancelled") in exports.events
    assert not private.exists()


def test_cancel_before_claim_marks_job_failed_without_render(tmp_path):
    exports = _FakeExports()
    event = threading.Event()
    event.set()
    called = []
    deps = _deps(tmp_path, exports, lambda req: called.append(req) or "")
    with pytest.raises(ExportCancelled):
        execute(_request(), deps, cancel_event=event)
    assert called == []
    assert exports.events == [("fail", 1, "Export cancelled")]


def test_render_check_hook_raises_on_cancellation(tmp_path):
    event = threading.Event()
    event.set()
    token = exporting._CANCEL_EVENT.set(event)
    try:
        with pytest.raises(ExportCancelled):
            exporting.raise_if_cancelled()
    finally:
        exporting._CANCEL_EVENT.reset(token)
    assert exporting.cancellation_requested() is False
