"""Stage 14 job state guards: stale writers cannot publish over newer jobs."""

from __future__ import annotations

import pytest
from wenyi_backend.context import use_context
from wenyi_backend.errors import ApiError
from wenyi_desktop.local_backend import LocalBackend
from wenyi_desktop.main import create_context


@pytest.fixture
def catalog(tmp_path):
    context = create_context(tmp_path / "desktop")
    backend = context.repository
    assert isinstance(backend, LocalBackend)
    try:
        with use_context(context):
            yield backend
    finally:
        backend.close()


def test_stale_job_cannot_publish_result_after_pause_or_newer_resume(catalog):
    pid = catalog.create_project("Recovery", "en", "zh", {})
    first = catalog.admit_job(
        pid, "translation", "run-one", project_status="translating", run_id="run-one"
    )
    assert catalog.set_job_status(first, "running", expected_status="queued")
    # The supervisor records a pause; a late writer still claiming `running` is stale.
    assert catalog.finish_workflow(
        pid,
        first,
        "paused",
        expected_status="running",
        project_status="paused",
        error=None,
    )
    assert not catalog.finish_workflow(
        pid,
        first,
        "done",
        expected_status="running",
        project_status="done",
        error=None,
    )
    assert catalog.get_job(first)["status"] == "paused"
    assert catalog.get_project(pid)["status"] == "paused"

    second = catalog.admit_job(
        pid, "translation", "run-two", project_status="translating", run_id="run-two"
    )
    assert catalog.set_job_status(second, "running", expected_status="queued")
    # Even if an old job record is still paused, completion cannot overwrite project status.
    assert not catalog.finish_workflow(
        pid,
        first,
        "done",
        expected_status="paused",
        project_status="done",
        error=None,
    )
    assert catalog.get_project(pid)["status"] == "translating"
    assert catalog.latest_workflow_job(pid)["id"] == second
    assert catalog.get_job(second)["status"] == "running"


def test_project_admission_rejects_second_active_task_until_terminal(catalog):
    pid = catalog.create_project("Admission", "en", "zh", {})
    first = catalog.admit_job(
        pid, "translation", "run-one", project_status="translating", run_id="run-one"
    )
    with pytest.raises(ApiError):
        catalog.admit_job(
            pid, "translation", "run-two", project_status="translating", run_id="run-two"
        )
    assert catalog.get_project(pid)["status"] == "translating"
    assert catalog.active_run_id(pid, "translation") == "run-one"
    assert catalog.finish_workflow(
        pid,
        first,
        "error",
        expected_status="queued",
        project_status="error",
        error="failed before start",
    )
    assert catalog.active_run_id(pid, "translation") is None
