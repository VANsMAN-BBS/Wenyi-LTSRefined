"""Real multi-process scheduler competition, crash reclamation and stale-holder fencing."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from wenyi_core.llm.policy import RequestPolicyConfig, resolve_request_policy
from wenyi_core.llm.scheduler import SharedRequestScheduler

WORKER = Path(__file__).with_name("scheduler_worker_fixture.py")


def _env() -> dict[str, str]:
    core = str(Path(__file__).resolve().parents[1])
    env = dict(os.environ)
    env["PYTHONPATH"] = core + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONUTF8"] = "1"
    return env


def _max_overlap(events: list[dict]) -> int:
    # Release events sort before acquire events at the same timestamp so back-to-back
    # handoffs are not counted as overlap.
    ordered = []
    for event in events:
        ordered.append((event["start"], 1))
        ordered.append((event["end"], 0))
    ordered.sort(key=lambda item: (item[0], item[1]))
    active = peak = 0
    for _, delta in ordered:
        active += 1 if delta else -1
        peak = max(peak, active)
    return peak


def _policy(limit: int):
    return resolve_request_policy(
        RequestPolicyConfig.model_validate(
            {"concurrency": {"provider_requests": limit, "global_requests": 8}}
        )
    )


def test_multiprocess_request_and_task_limits_never_oversubscribe(tmp_path):
    scheduler_path = tmp_path / "scheduler.sqlite3"
    limit = 2
    processes = []
    logs = []
    for index in range(4):
        log_file = tmp_path / f"events-{index}.json"
        logs.append(log_file)
        processes.append(
            subprocess.Popen(
                [
                    sys.executable,
                    str(WORKER),
                    "stress",
                    str(scheduler_path),
                    str(log_file),
                    "12",
                    str(limit),
                    "0.025",
                ],
                env=_env(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        )
    for process in processes:
        stdout, stderr = process.communicate(timeout=30)
        assert process.returncode == 0, f"worker failed: {stdout}\n{stderr}"
    events = [event for log in logs for event in json.loads(log.read_text(encoding="utf-8"))]
    requests = [event for event in events if event["kind"] == "request"]
    tasks = [event for event in events if event["kind"] == "task"]
    assert len(requests) == 4 * 12 and len(tasks) == 4 * 12
    assert _max_overlap(requests) <= limit
    assert _max_overlap(tasks) <= limit
    assert _max_overlap(requests) >= 2
    assert _max_overlap(tasks) >= 2
    scheduler = SharedRequestScheduler(scheduler_path)
    assert scheduler.request_stats("local", "demo").active_global == 0
    scheduler.close()
    import sqlite3

    connection = sqlite3.connect(scheduler_path)
    assert connection.execute("SELECT COUNT(*) FROM request_leases").fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM task_leases").fetchone()[0] == 0
    connection.close()


def test_killed_process_leases_expire_and_new_fencing_tokens_replace_them(tmp_path):
    scheduler_path = tmp_path / "scheduler.sqlite3"
    process = subprocess.Popen(
        [sys.executable, str(WORKER), "crash_hold", str(scheduler_path), "1", "1"],
        env=_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        line = process.stdout.readline()
        held = json.loads(line)
        process.kill()
        process.wait(timeout=5)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()
    scheduler = SharedRequestScheduler(scheduler_path, ttl_seconds=0.5)
    started = time.monotonic()
    try:
        request_id = scheduler.acquire_request("local", "demo", _policy(1))
        task_id = scheduler.acquire_task("translation", 1, project_id="p")
        elapsed = time.monotonic() - started
        assert scheduler.lease_fencing_token(request_id) > held["request_token"]
        assert scheduler.lease_fencing_token(task_id, kind="task") > held["task_token"]
        assert not scheduler.request_lease_valid(held["request_lease"])
        assert not scheduler.task_lease_valid(held["task_lease"])
    finally:
        scheduler.close()
    assert elapsed < 5


def test_paused_live_process_cannot_renew_release_or_commit_after_reclaim(tmp_path):
    scheduler_path = tmp_path / "scheduler.sqlite3"
    signal_file = tmp_path / "reclaimed.signal"
    result_file = tmp_path / "stale-result.json"
    process = subprocess.Popen(
        [
            sys.executable,
            str(WORKER),
            "stale_holder",
            str(scheduler_path),
            str(signal_file),
            str(result_file),
        ],
        env=_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        line = process.stdout.readline()
        assert line, process.stderr.read()
        held = json.loads(line)
        time.sleep(0.55)
        replacement = SharedRequestScheduler(scheduler_path, ttl_seconds=0.4)
        new_request = replacement.acquire_request("local", "demo", _policy(1))
        new_task = replacement.acquire_task("translation", 1, project_id="p")
        new_request_token = replacement.lease_fencing_token(new_request)
        new_task_token = replacement.lease_fencing_token(new_task, kind="task")
        signal_file.write_text("go", encoding="utf-8")
        process.wait(timeout=10)
        assert process.returncode == 0, process.stderr.read()
        result = json.loads(result_file.read_text(encoding="utf-8"))
        assert set(result["lost"]) == {held["request_lease"], held["task_lease"]}
        assert result["request_valid"] is False and result["task_valid"] is False
        assert new_request_token > held["request_token"]
        assert new_task_token > held["task_token"]
        assert replacement.request_lease_valid(new_request)
        assert replacement.task_lease_valid(new_task)
        assert replacement.lease_fencing_token(new_request) == new_request_token
        assert replacement.lease_fencing_token(new_task, kind="task") == new_task_token
        replacement.close()
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()
