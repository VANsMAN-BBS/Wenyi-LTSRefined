"""Subprocess worker for Stage 14 cross-process scheduler tests."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from wenyi_core.llm.policy import RequestPolicyConfig, resolve_request_policy
from wenyi_core.llm.scheduler import SharedRequestScheduler


def _policy(provider_requests: int = 2) -> object:
    return resolve_request_policy(
        RequestPolicyConfig.model_validate(
            {"concurrency": {"provider_requests": provider_requests, "global_requests": 8}}
        )
    )


def stress(path: str, log_file: str, iterations: int, limit: int, hold: float) -> None:
    scheduler = SharedRequestScheduler(path, ttl_seconds=5)
    events: list[dict] = []
    try:
        for _ in range(iterations):
            request_id = scheduler.acquire_request("local", "demo", _policy(limit))
            started = time.time()
            time.sleep(hold)
            ended = time.time()
            scheduler.release_request(request_id)
            events.append({"kind": "request", "start": started, "end": ended})
        for _ in range(iterations):
            task_id = scheduler.acquire_task("translation", limit, project_id="p")
            started = time.time()
            time.sleep(hold)
            ended = time.time()
            scheduler.release_task(task_id)
            events.append({"kind": "task", "start": started, "end": ended})
    finally:
        scheduler.close()
    Path(log_file).write_text(json.dumps(events), encoding="utf-8")


def crash_hold(path: str, request_limit: int, task_limit: int) -> None:
    scheduler = SharedRequestScheduler(path, ttl_seconds=0.5)
    request_id = scheduler.acquire_request("local", "demo", _policy(request_limit))
    task_id = scheduler.acquire_task("translation", task_limit, project_id="p")
    print(
        json.dumps(
            {
                "request_lease": request_id,
                "request_token": scheduler.lease_fencing_token(request_id),
                "task_lease": task_id,
                "task_token": scheduler.lease_fencing_token(task_id, kind="task"),
            }
        ),
        flush=True,
    )
    time.sleep(30)


def stale_holder(path: str, signal_file: str, result_file: str) -> None:
    scheduler = SharedRequestScheduler(path, ttl_seconds=0.4)
    # Simulate a process whose heartbeat has stopped while its request/task remain live.
    scheduler._closed = True
    request_id = scheduler.acquire_request("local", "demo", _policy(1))
    task_id = scheduler.acquire_task("translation", 1, project_id="p")
    print(
        json.dumps(
            {
                "request_lease": request_id,
                "request_token": scheduler.lease_fencing_token(request_id),
                "task_lease": task_id,
                "task_token": scheduler.lease_fencing_token(task_id, kind="task"),
            }
        ),
        flush=True,
    )
    deadline = time.monotonic() + 15
    while not os.path.exists(signal_file):
        if time.monotonic() >= deadline:
            raise RuntimeError("timed out waiting for reclaim signal")
        time.sleep(0.02)
    lost = scheduler._renew_leases()
    request_valid = scheduler.request_lease_valid(request_id)
    task_valid = scheduler.task_lease_valid(task_id)
    # A stale holder's release must not delete the replacement leases.
    scheduler.release_request(request_id)
    scheduler.release_task(task_id)
    Path(result_file).write_text(
        json.dumps(
            {
                "lost": list(lost),
                "request_valid": request_valid,
                "task_valid": task_valid,
                "request_released": not scheduler.request_lease_valid(request_id),
                "task_released": not scheduler.task_lease_valid(task_id),
            }
        ),
        encoding="utf-8",
    )


def main() -> None:
    mode = sys.argv[1]
    if mode == "stress":
        stress(sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), float(sys.argv[6]))
    elif mode == "crash_hold":
        crash_hold(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))
    elif mode == "stale_holder":
        stale_holder(sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        raise SystemExit(f"unknown mode {mode}")


if __name__ == "__main__":
    main()
