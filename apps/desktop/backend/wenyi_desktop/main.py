"""Desktop application assembly: one catalog, credential store, and runtime per app."""

from __future__ import annotations

import asyncio
import importlib.metadata
import logging
import os
import sys
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path

import anyio
from fastapi import Request, WebSocketDisconnect
from fastapi.responses import JSONResponse
from wenyi_backend.application import create_app as create_http_app
from wenyi_backend.context import BackendContext, use_context
from wenyi_backend.errors import ApiError, api_error_handler
from wenyi_core.errors import SchemaTooNew
from wenyi_core.observability import configure_logging

from . import catalog, paths
from .diagnostics import (
    DiagnosticsMiddleware,
    EngineDiagnostics,
    Reporter,
    StartupFailure,
    StartupFailureCode,
    scope,
)
from .local_backend import PROJECT_SCHEMA_TOO_NEW, LocalBackend
from .local_credentials import CredentialStore, build_local_client, system_keyring
from .local_runtime import (
    LocalRuntime,
    progress_snapshot,
    run_workflow_sync,
    statistics_snapshot,
)
from .settings import DesktopSettings

log = logging.getLogger(__name__)

# A local run can legitimately publish nothing for minutes (one long model call),
# and an idle socket looks exactly like a dead one to the renderer. The frame is
# the only proof that the link is still carrying data.
HEARTBEAT_SECONDS = 30.0
HEARTBEAT_FRAME = '{"kind": "heartbeat"}'


class DesktopServices:
    def __init__(self, backend: LocalBackend):
        self.backend = backend
        self.runtime: LocalRuntime | None = None

    def connect(self):
        if self.runtime is None:
            raise RuntimeError("Desktop workers have not started")
        return self.runtime.hub

    def release(self, cache):
        # The app owns the shared hub, individual jobs only borrow it.
        pass

    async def enqueue(self, name, **kwargs):
        if self.runtime is None:
            raise RuntimeError("Desktop workers have not started")
        return self.runtime.enqueue(name, **kwargs)

    def notify_workflow_pause(self, run_id: str) -> None:
        if (runtime := self.runtime) is not None:
            runtime.notify_pause(run_id)

    def begin_shutdown(self) -> None:
        if self.runtime is not None:
            self.runtime.begin_shutdown()

    def progress_snapshot(self, pid):
        return progress_snapshot(self.backend, self.runtime, pid)

    def statistics_snapshot(self, pid, job):
        return statistics_snapshot(self.runtime, pid, job)

    def health(self):
        with self.backend.transaction() as connection:
            connection.execute("SELECT 1")

    async def relay(self, websocket, pid):
        with self.connect().subscribe(pid) as queue:
            project = await asyncio.to_thread(self.backend.get_project, pid)
            chapters = await asyncio.to_thread(self.backend.chapter_summaries, pid)
            await websocket.send_json(
                {"kind": "snapshot", "project": project or {}, "chapters": chapters}
            )
            disconnected = asyncio.create_task(websocket.receive())
            received = None
            try:
                while not disconnected.done():
                    if received is None:
                        received = asyncio.create_task(queue.get())
                    done, _ = await asyncio.wait(
                        {disconnected, received},
                        timeout=HEARTBEAT_SECONDS,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if disconnected in done:
                        break
                    if received not in done:
                        # The wait stays pending, so a later event is still
                        # delivered on the next pass through the loop.
                        await websocket.send_text(HEARTBEAT_FRAME)
                        continue
                    data = received.result()
                    received = None
                    if data is None:
                        break
                    await websocket.send_text(data)
            except WebSocketDisconnect:
                pass
            finally:
                pending = [disconnected]
                if received is not None:
                    pending.append(received)
                for task in pending:
                    task.cancel()
                # An owning ASGI cancel scope may keep cancelling at each await.
                # Drain our children without turning their cancellation into a
                # second, unrelated CancelledError that escapes that scope.
                with anyio.CancelScope(shield=True):
                    await asyncio.gather(*pending, return_exceptions=True)


def create_context(
    workspace: str | Path,
    *,
    api_token: str | None = None,
    config_path: str | None = None,
    credentials: CredentialStore | None = None,
    library_root: str | Path | None = None,
    install_root: str | Path | None = None,
) -> BackendContext:
    try:
        backend = LocalBackend(
            workspace,
            config_path,
            library_root=library_root,
            install_root=install_root,
        )
    except catalog.UnsupportedCatalogFormat as error:
        raise StartupFailure(StartupFailureCode.LEGACY_CATALOG) from error
    credentials = credentials or CredentialStore(backend.workspace, vault_factory=system_keyring)
    if credentials.database != backend.database:
        raise ValueError("Desktop credentials must belong to the selected data root")
    return assemble_context(backend, credentials, DesktopServices(backend), api_token)


def assemble_context(
    backend: LocalBackend,
    credentials: CredentialStore,
    services: DesktopServices,
    api_token: str | None = None,
) -> BackendContext:
    return BackendContext(
        repository=backend,
        settings_store=DesktopSettings(backend, credentials),
        exports=backend,
        telemetry=services,
        storage_for=backend.storage_for,
        read_storage_for=lambda pid: backend.storage_for(pid, create=False, upgrade=True),
        build_client=lambda config: build_local_client(config, credentials),
        connection_credential=credentials.resolve,
        run_workflow_sync=run_workflow_sync,
        notify_workflow_pause=services.notify_workflow_pause,
        enqueue=services.enqueue,
        data_dir=str(paths.projects(backend.workspace)),
        project_dir=lambda pid: str(backend.project_dir(pid)),
        new_project_dir=backend.new_project_dir,
        source_paths=backend,
        health=services.health,
        update_term=lambda pid, storage, source, term: storage.update_term(source, term),
        api_token=api_token,
        remove_project=backend.remove_project,
        storage_scope=backend.storage_scope,
        glossary_catalog=backend.open_glossary_catalog,
    )


def verify_version_handshake() -> None:
    """Refuse to serve when the native shell and this engine are different builds.

    The shell injects the expected PEP 440 distribution version from the same
    build identity as its native SemVer. Compare the complete installed version,
    including prerelease and local identifiers. Older launchers and uninstalled
    source builds can lack one side of the check; keep their warning-only path.
    """
    expected_version = os.environ.get("WENYI_DESKTOP_ENGINE_VERSION")
    if expected_version is None:
        # Older launchers supplied only the native version (identical for stable releases).
        expected_version = os.environ.get("WENYI_DESKTOP_VERSION")
    if expected_version is None:
        print(
            "wenyi-desktop: launcher did not set WENYI_DESKTOP_VERSION; "
            "skipping the shell/engine version handshake.",
            file=sys.stderr,
            flush=True,
        )
        return
    try:
        engine_version = importlib.metadata.version("wenyi-desktop")
    except importlib.metadata.PackageNotFoundError:
        print(
            "wenyi-desktop: installed engine version is unknown; "
            "skipping the shell/engine version handshake.",
            file=sys.stderr,
            flush=True,
        )
        return
    if engine_version != expected_version:
        raise StartupFailure(StartupFailureCode.VERSION_MISMATCH)


def create_app(
    workspace: str | Path | None = None,
    *,
    context: BackendContext | None = None,
    api_token: str | None = None,
    diagnostics: Reporter | None = None,
    library_root: str | Path | None = None,
    install_root: str | Path | None = None,
    engine_diagnostics: EngineDiagnostics | None = None,
    isolate_workflows: bool = False,
):
    verify_version_handshake()

    from .desktop import ORIGINS
    from .routers import (
        credentials,
        desktop_export,
        library_location,
        project_import,
    )

    # The sidecar owns its own stderr; stdout carries the parent/child protocol.
    configure_logging(service="wenyi-desktop")

    if context is None:
        if workspace is None:
            raise ValueError("Desktop requires an explicit workspace")
        context = create_context(
            workspace,
            api_token=api_token,
            library_root=library_root,
            install_root=install_root,
        )
    backend = context.repository
    assert isinstance(backend, LocalBackend)
    settings = context.settings_store
    assert isinstance(settings, DesktopSettings)
    services = context.telemetry
    assert isinstance(services, DesktopServices)
    lifecycle = engine_diagnostics or EngineDiagnostics(diagnostics)

    @asynccontextmanager
    async def lifespan(app):
        with use_context(context), scope(diagnostics):
            if isolate_workflows:
                from .workflow_child import workflow_supervisor

                runtime_context = replace(
                    context, run_workflow_process=workflow_supervisor(context, diagnostics)
                )
            else:
                runtime_context = context
            with lifecycle.observe("runtime"):
                runtime = LocalRuntime(backend, runtime_context, diagnostics=diagnostics)
            services.runtime = runtime
            try:
                with lifecycle.observe("runtime"):
                    await runtime.start()
                yield
            finally:
                with lifecycle.observe("shutdown"):
                    try:
                        await runtime.stop()
                    finally:
                        services.runtime = None
                        settings.credentials.clear_session()
                        backend.close()

    app = create_http_app(
        context,
        lifespan=lifespan,
        origins=list(ORIGINS),
        handle_errors=diagnostics is None,
    )

    @app.exception_handler(SchemaTooNew)
    async def schema_too_new(request: Request, error: SchemaTooNew) -> JSONResponse:
        # Read stores open lazily, after storage_for has returned. Keep their
        # refusal identical to an eager writable open without changing that lifetime.
        return await api_error_handler(
            request, ApiError(PROJECT_SCHEMA_TOO_NEW, 409, error.message)
        )

    app.include_router(credentials.router)
    app.include_router(desktop_export.router)
    app.include_router(project_import.router)
    app.include_router(library_location.router)
    if diagnostics is not None:
        app.add_middleware(DiagnosticsMiddleware, reporter=diagnostics, origins=ORIGINS)
        if settings.credentials.vault is None:
            diagnostics.emit("credentials_degraded")
    return app
