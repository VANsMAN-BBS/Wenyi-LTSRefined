"""Book and source-preview work, without scheduler or task-state ownership."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from wenyi_core.config import Config
from wenyi_core.events import ProgressFn
from wenyi_core.llm.base import LLMClient

from ..context import BackendStorage
from ..ports.projects import ProjectRepository
from ..source_view import book_preview
from .contracts import ExecutionRequest
from .ports import WorkflowRunnerFactory


@dataclass(frozen=True)
class OperationServices:
    projects: ProjectRepository
    config_for: Callable[[str, str | None], Config]
    source_for: Callable[[str], str]
    build_client: Callable[[Config], LLMClient]
    exports_dir: Callable[[str], str]
    build_workflow: WorkflowRunnerFactory


def parse_source(
    pid: str,
    storage: BackendStorage,
    config: Config,
    progress: ProgressFn,
    services: OperationServices,
) -> str:
    from wenyi_core.pipeline.prepare.input_preparation import parse_document

    source = services.source_for(pid)
    project = services.projects.get_project(pid)
    if project is None:
        raise ValueError(f"Project not found: {pid}")
    progress(0, 1, "progress.stage.parsing")
    doc = parse_document(storage, source, config)
    preview = book_preview(doc, project["fmt"])
    # Parse jobs run without a workflow runner, so acquire the project writer lock
    # explicitly before publishing the preview into project state.
    with storage.lock():
        storage.write_artifact("preview.json", preview)
    progress(1, 1, "progress.stage.parsed")
    return "uploaded"


def book_operation(
    request: ExecutionRequest,
    storage: BackendStorage,
    config: Config,
    client: LLMClient,
    progress: ProgressFn,
    services: OperationServices,
) -> str:
    if request.params.get("autofix") is not None:
        config.pipeline.review_autofix = request.params["autofix"]
    orch = services.build_workflow(config, client, storage, workflow_run_id=request.run_id)
    source = services.source_for(request.project_id)
    if request.kind == "prepare":
        orch.prepare_for_translation(source, progress=progress)
        return "prepared"
    if request.kind == "review":
        orch.run_review(source, progress=progress)
        return "reviewed"
    steps = {"translate"}
    if config.pipeline.review:
        steps.add("review")
    orch.run_steps(source, steps, progress=progress)
    return "done"


def run_operation(
    request: ExecutionRequest,
    storage: BackendStorage,
    progress: ProgressFn,
    bind_client: Callable[[LLMClient], None],
    *,
    services: OperationServices,
) -> str:
    pid, kind = request.project_id, request.kind
    config = services.config_for(pid, request.run_id)
    if kind == "parse":
        return parse_source(pid, storage, config, progress, services)
    if kind == "prepare" and not storage.exists():
        # Source inspection survives missing credentials or failed AI preparation.
        parse_source(pid, storage, config, progress, services)
    client = services.build_client(config)
    bind_client(client)
    try:
        with client.interrupt_scope():
            from wenyi_core.llm.operations import configured_operations

            if request.params.get("autofix") is not None:
                config.pipeline.review_autofix = request.params["autofix"]
            client.validate_credentials(
                configured_operations(
                    config,
                    "review"
                    if kind == "review"
                    else "prepare"
                    if kind == "prepare"
                    else "translate",
                )
            )
            category = (
                "autofix"
                if kind == "review" and request.params.get("autofix") is True
                else "review"
                if kind == "review"
                else "translation"
            )
            with client.task_scope(category):
                return book_operation(request, storage, config, client, progress, services)
    finally:
        client.close()
