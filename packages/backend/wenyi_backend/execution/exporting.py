"""Render snapshots separately from locked export claim, publication and terminal state."""

from __future__ import annotations

import asyncio
import shutil
import threading
from collections.abc import Callable
from contextlib import closing
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ..context import BackendStorage
from ..ports.exports import ExportExecutionStore, persisted_export_id
from ..ports.jobs import JobRepository
from .contracts import ExportRequest
from .operations import OperationServices


class ExportCancelled(Exception):
    """The export was cancelled before publication; no partial output was published."""

    code = "export_cancelled"


_CANCEL_EVENT: ContextVar[threading.Event | None] = ContextVar(
    "wenyi_export_cancel_event", default=None
)


def cancellation_requested() -> bool:
    """Whether the current export render has been asked to stop cooperatively."""
    event = _CANCEL_EVENT.get()
    return bool(event and event.is_set())


def raise_if_cancelled() -> None:
    """Abort the current render before it mutates or publishes more output."""
    if cancellation_requested():
        raise ExportCancelled("Export cancelled")


@dataclass(frozen=True)
class ExportDependencies:
    jobs: JobRepository
    storage_for: Callable[[str], BackendStorage]
    render: Callable[[ExportRequest], str]
    exports: ExportExecutionStore
    # Optional resolver for the per-export private directory. Only a directory named
    # exactly the export id under an ``exports`` parent may be cleaned; formal export
    # files of other ids (or a published output) are never touched.
    private_dir: Callable[[ExportRequest], str | None] | None = None


def render_export(
    pid: str,
    *,
    export_id: int,
    fmt: str,
    services: OperationServices,
    storage_for: Callable[[str], BackendStorage],
    run_id: str | None = None,
    parsed_source_sha256: str | None = None,
    bilingual: bool = False,
    order: Literal["target_first", "source_first"] = "target_first",
    about_page: bool = True,
    preserve_source_style: bool = False,
) -> str:
    """Return a complete private output; only the coordinator may publish it."""
    from wenyi_core import BookExport
    from wenyi_core.pipeline.prepare.input_preparation import load_parsed_document
    from wenyi_core.storage.language_policies import persist_plan
    from wenyi_core.storage.run_store import ExportSnapshotStore, source_sha256

    from ..export_plan import export_filename

    with closing(storage_for(pid)) as storage:
        source = services.source_for(pid)
        source_digest = source_sha256(source)
        config = services.config_for(pid, run_id)
        project = services.projects.get_project(pid)
        if project is None:
            raise ValueError(f"Project not found: {pid}")
        out_dir = Path(services.exports_dir(pid)) / str(export_id)
        try:
            raise_if_cancelled()
            out_dir.mkdir(parents=True, exist_ok=True)
            out_path = str(out_dir / export_filename(project, config.target_lang, fmt, bilingual))
            if parsed_source_sha256 is None:
                snapshot = storage.create_export_snapshot(actual_sha256=source_digest)
            else:
                if source_digest != parsed_source_sha256:
                    raise ValueError("Source changed after export was requested")
                document = load_parsed_document(
                    storage, source, config, actual_sha256=source_digest
                )
                if document is None:
                    raise ValueError(
                        "The matching parsed source is no longer available; parse again"
                    )
                snapshot = ExportSnapshotStore.from_parsed_document(
                    storage.run_dir, document, source_digest
                )
                del document
            raise_if_cancelled()
            with storage.assemble_lock():
                raise_if_cancelled()
                edition = BookExport(
                    snapshot,
                    source,
                    format=fmt,
                    bilingual=bilingual,
                    source_first=order == "source_first",
                    preserve_source_style=preserve_source_style,
                    about_page=about_page,
                )
                persist_plan(storage, edition.policy)
                edition.write(out_path, pdf_timeout=config.pipeline.babeldoc_timeout)
                raise_if_cancelled()
            if source_sha256(source) != source_digest:
                raise ValueError(
                    "Source changed during export; ensure the file is stable and retry"
                )
            raise_if_cancelled()
            return out_path
        except BaseException:
            # The per-export directory is private until publish_export commits it.
            shutil.rmtree(out_dir, ignore_errors=True)
            raise


def _cleanup_private(
    request: ExportRequest, dependencies: ExportDependencies, output: str | None
) -> None:
    """Remove only an unpublished per-export private directory, never formal exports."""
    raw = dependencies.private_dir(request) if dependencies.private_dir is not None else None
    if raw is None and output:
        candidate = Path(output)
        if (
            candidate.parent.name == str(request.export_id)
            and candidate.parent.parent.name == "exports"
        ):
            raw = str(candidate.parent)
    if not raw:
        return
    path = Path(raw)
    try:
        resolved = path.resolve()
        parent = resolved.parent.resolve()
    except OSError:
        return
    if (
        path.name != str(request.export_id)
        or resolved.name != str(request.export_id)
        or parent.name != "exports"
    ):
        return
    if resolved.is_dir():
        shutil.rmtree(resolved, ignore_errors=True)


def execute(
    request: ExportRequest,
    dependencies: ExportDependencies,
    cancel_event: threading.Event | None = None,
) -> int:
    pid, export_id = request.project_id, request.export_id
    token = _CANCEL_EVENT.set(cancel_event)
    try:
        with closing(dependencies.storage_for(pid)) as storage, storage.export_lock(export_id):
            job_id = None
            if request.run_id:
                job = _matching_job(request, dependencies)
                if job is None or job["status"] != "queued":
                    return export_id
                job_id = job["id"]
            if cancel_event is not None and cancel_event.is_set():
                dependencies.exports.fail_export(pid, export_id, "Export cancelled", job_id=job_id)
                raise ExportCancelled("Export cancelled")
            if not dependencies.exports.claim_export(pid, export_id, job_id=job_id):
                return export_id
            output: str | None = None
            try:
                raise_if_cancelled()
                output = dependencies.render(request)
                raise_if_cancelled()
                dependencies.exports.publish_export(pid, export_id, output, job_id=job_id)
                return export_id
            except BaseException as error:
                # Native render panics arrive as BaseException subclasses; record the
                # failure states under the export lock before re-raising.
                _cleanup_private(request, dependencies, output)
                cancelled = isinstance(error, ExportCancelled) or (
                    cancel_event is not None and cancel_event.is_set()
                )
                dependencies.exports.fail_export(
                    pid,
                    export_id,
                    "Export cancelled" if cancelled else str(error),
                    job_id=job_id,
                )
                if cancelled:
                    raise ExportCancelled("Export cancelled") from error
                raise
    finally:
        _CANCEL_EVENT.reset(token)


def _matching_job(request: ExportRequest, dependencies: ExportDependencies) -> dict | None:
    job = dependencies.jobs.get_job_by_arq_id(request.run_id) if request.run_id else None
    if (
        job
        and job["kind"] == "export"
        and job["project_id"] == request.project_id
        and persisted_export_id(job["params"]) == request.export_id
    ):
        return job
    return None


async def run(request: ExportRequest, dependencies: ExportDependencies) -> int:
    # Before acquiring the lock this delivery owns nothing. Leave unclaimed jobs
    # for redelivery or locked orphan recovery rather than failing another writer.
    cancel_event = threading.Event()
    task = asyncio.create_task(asyncio.to_thread(execute, request, dependencies, cancel_event))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        # Ask the real execution unit to stop cooperatively, wait until it has
        # exited (so cleanup cannot race a still-running writer), and never publish
        # an incomplete result after cancellation was requested.
        cancel_event.set()
        try:
            await asyncio.shield(task)
        except ExportCancelled:
            pass
        except Exception:  # noqa: BLE001 - cancellation still owns the caller's outcome.
            pass
        raise
