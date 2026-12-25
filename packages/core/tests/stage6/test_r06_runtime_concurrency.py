"""Stage 6 R-06: Desktop LocalRuntime global workflow concurrency limit."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from wenyi_desktop.local_runtime import (
    DEFAULT_MAX_WORKFLOWS,
    MAX_WORKFLOWS_ENV,
    MAX_WORKFLOWS_LIMIT,
    LocalRuntime,
    _resolve_workflow_limit,
)


def _runtime(limit: int) -> LocalRuntime:
    runtime = object.__new__(LocalRuntime)
    runtime.accepting = True
    runtime.max_workflows = limit
    runtime._workflow_slots = asyncio.Semaphore(limit)
    runtime._submitted = set()
    runtime._workflows = set()
    runtime._active = {}
    runtime._cancelling = set()
    runtime._pause_requests = {}
    runtime._stopping = asyncio.Event()
    runtime.backend = SimpleNamespace(
        get_job_by_arq_id=lambda run_id: {"project_id": "p", "status": "queued"}
    )
    return runtime


def test_workflow_limit_defaults_bounds_and_environment(monkeypatch):
    assert DEFAULT_MAX_WORKFLOWS == 8
    assert MAX_WORKFLOWS_LIMIT == 32
    monkeypatch.delenv(MAX_WORKFLOWS_ENV, raising=False)
    assert _resolve_workflow_limit(None) == DEFAULT_MAX_WORKFLOWS
    monkeypatch.setenv(MAX_WORKFLOWS_ENV, "3")
    assert _resolve_workflow_limit(None) == 3
    assert _resolve_workflow_limit(2) == 2
    for invalid in (0, -1, MAX_WORKFLOWS_LIMIT + 1, True):
        with pytest.raises(ValueError):
            _resolve_workflow_limit(invalid)
    monkeypatch.setenv(MAX_WORKFLOWS_ENV, "not-a-number")
    with pytest.raises(ValueError):
        _resolve_workflow_limit(None)


def test_enqueue_ten_workflows_never_exceeds_global_limit():
    async def scenario():
        runtime = _runtime(3)
        active = {"now": 0, "max": 0}
        completed: list[str] = []

        async def observed(name, values, run_id):
            active["now"] += 1
            active["max"] = max(active["max"], active["now"])
            await asyncio.sleep(0.04)
            active["now"] -= 1
            completed.append(run_id)

        runtime._run_observed = observed
        for index in range(10):
            runtime.enqueue(
                "run_translation",
                _job_id=f"run-{index}",
                run_id=f"run-{index}",
                project_id="p",
            )
        tasks = tuple(runtime._workflows)
        assert len(tasks) == 10
        await asyncio.gather(*tasks)
        assert active["max"] == 3
        assert sorted(completed) == [f"run-{index}" for index in range(10)]
        assert runtime.idle

    asyncio.run(scenario())


def test_queued_workflows_do_not_start_after_admission_closes():
    async def scenario():
        runtime = _runtime(1)
        release = asyncio.Event()
        observed: list[str] = []
        interrupted: list[str] = []
        first_started = asyncio.Event()

        async def observed_job(name, values, run_id):
            observed.append(run_id)
            first_started.set()
            await release.wait()

        runtime._run_observed = observed_job
        runtime._interrupt = lambda run_id, reason: interrupted.append(run_id) or True
        for index in range(3):
            runtime.enqueue(
                "run_translation",
                _job_id=f"queued-{index}",
                run_id=f"queued-{index}",
                project_id="p",
            )
        tasks = tuple(runtime._workflows)
        await asyncio.wait_for(first_started.wait(), 2)
        runtime.accepting = False
        release.set()
        await asyncio.wait_for(asyncio.gather(*tasks), 3)
        assert observed == ["queued-0"]
        assert sorted(interrupted) == ["queued-1", "queued-2"]
        assert runtime.idle

    asyncio.run(scenario())


def test_enqueue_does_not_duplicate_submitted_run():
    async def scenario():
        runtime = _runtime(2)

        async def observed_job(name, values, run_id):
            await asyncio.sleep(0.01)

        runtime._run_observed = observed_job
        runtime.enqueue("run_translation", _job_id="same", run_id="same", project_id="p")
        runtime.enqueue("run_translation", _job_id="same", run_id="same", project_id="p")
        assert len(runtime._workflows) == 1
        await asyncio.gather(*tuple(runtime._workflows))
        assert runtime.idle
        assert len(runtime._submitted) == 0

    asyncio.run(scenario())
