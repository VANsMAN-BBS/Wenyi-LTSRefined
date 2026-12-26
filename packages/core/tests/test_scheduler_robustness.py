"""Fencing, expired-lease, rollback and stale-holder robustness tests for Stage 14."""

from __future__ import annotations

import sqlite3
import threading
import time

import pytest
from wenyi_core.llm.configuration import LLMConfig
from wenyi_core.llm.limits import LeaseLostError, RequestCancelled, RequestLimits
from wenyi_core.llm.policy import RequestPolicyConfig, resolve_request_policy
from wenyi_core.llm.router import RoutedLLMClient
from wenyi_core.llm.scheduler import SharedRequestScheduler

from .http_provider_fixture import (
    SECRET,
    ProviderHTTPServer,
    collect_events,
    completion,
    json_response,
)
from .model_fixtures import routes_for


def _config(base_url: str = "http://127.0.0.1:1", *, provider_requests: int = 1) -> LLMConfig:
    return LLMConfig.model_validate(
        {
            "providers": {
                "local": {
                    "kind": "openai-compatible",
                    "base_url": base_url,
                    "max_retries": 0,
                }
            },
            "models": {"local/demo": {}},
            "routes": routes_for("local/demo"),
            "request_policy": {
                "concurrency": {"provider_requests": provider_requests, "global_requests": 4},
                "retry": {"max_retries": 0},
                "timeouts": {
                    "connect_seconds": 1,
                    "first_byte_seconds": 5,
                    "first_token_seconds": 5,
                    "stream_idle_seconds": 5,
                    "total_request_seconds": 5,
                    "task_seconds": 10,
                },
            },
        }
    )


def _request_policy(limit: int = 1) -> object:
    return resolve_request_policy(
        RequestPolicyConfig.model_validate({"concurrency": {"provider_requests": limit}})
    )


def test_expired_lease_is_not_revived_by_late_heartbeat(tmp_path):
    now = [1000.0]
    scheduler = SharedRequestScheduler(
        tmp_path / "scheduler.sqlite3", ttl_seconds=10, clock=lambda: now[0]
    )
    lost_events: list[tuple[str, ...]] = []
    scheduler.add_lease_lost_listener(lost_events.append)
    lease = scheduler.acquire_request("local", "demo", _request_policy())
    token = scheduler.lease_fencing_token(lease)
    assert token is not None and token > 0
    now[0] += 11
    lost = scheduler._renew_leases()
    assert lost == (lease,)
    assert lost_events == [(lease,)]
    assert not scheduler.request_lease_valid(lease)
    connection = sqlite3.connect(tmp_path / "scheduler.sqlite3")
    row = connection.execute(
        "SELECT expires_at, fencing_token FROM request_leases WHERE lease_id=?", (lease,)
    ).fetchone()
    connection.close()
    assert row == (1010.0, token)
    scheduler.close()


def test_reclaimed_lease_token_fences_old_holder(tmp_path):
    now = [2000.0]
    path = tmp_path / "scheduler.sqlite3"
    old = SharedRequestScheduler(path, ttl_seconds=10, clock=lambda: now[0])
    new = SharedRequestScheduler(path, ttl_seconds=10, clock=lambda: now[0])
    old_lost: list[tuple[str, ...]] = []
    old.add_lease_lost_listener(old_lost.append)
    old_lease = old.acquire_request("local", "demo", _request_policy())
    old_token = old.lease_fencing_token(old_lease)
    now[0] += 11
    new_lease = new.acquire_request("local", "demo", _request_policy())
    new_token = new.lease_fencing_token(new_lease)
    assert old_token is not None and new_token is not None and new_token > old_token
    assert not old.request_lease_valid(old_lease)
    assert new.request_lease_valid(new_lease)

    # The old holder cannot renew, release or inspect itself as valid after reclaim.
    assert old._renew_leases() == (old_lease,)
    assert old_lost == [(old_lease,)]
    old.release_request(old_lease)
    old.close()
    assert not old.request_lease_valid(old_lease)
    assert new.request_lease_valid(new_lease)
    assert new.lease_fencing_token(new_lease) == new_token
    new.release_request(new_lease)
    assert new.request_stats("local", "demo").active_global == 0
    new.close()


def test_task_scope_rejects_lease_reclaimed_while_operation_runs(tmp_path):
    now = [3000.0]
    path = tmp_path / "scheduler.sqlite3"
    config = LLMConfig.model_validate(
        {
            "providers": {"local": {"kind": "fake", "max_retries": 0}},
            "models": {"local/demo": {}},
            "routes": routes_for("local/demo"),
            "request_policy": {
                "concurrency": {"translation_tasks": 1},
                "retry": {"max_retries": 0},
            },
        }
    )
    scheduler = SharedRequestScheduler(path, ttl_seconds=10, clock=lambda: now[0])
    client = RoutedLLMClient(config, scheduler=scheduler)
    replacement = SharedRequestScheduler(path, ttl_seconds=10, clock=lambda: now[0])
    replacement_lease = None
    try:
        with pytest.raises(LeaseLostError):
            with client.task_scope("translation"):
                now[0] += 11
                replacement_lease = replacement.acquire_task("translation", 1)
        assert replacement_lease is not None
        assert replacement.task_lease_valid(replacement_lease)
        assert replacement.lease_fencing_token(replacement_lease, kind="task") is not None
    finally:
        if replacement_lease is not None:
            replacement.release_task(replacement_lease)
        client.close()
        replacement.close()


def test_request_result_is_rejected_after_lease_loss_mid_response(tmp_path):
    started = threading.Event()
    release = threading.Event()

    def behavior(handler, body):
        started.set()
        release.wait(timeout=5)
        json_response(handler, completion("late response"))

    path = tmp_path / "scheduler.sqlite3"
    with ProviderHTTPServer(behavior) as server:
        config = _config(server.base_url)
        first = SharedRequestScheduler(path, ttl_seconds=0.3)
        # Suppress heartbeat so the lease genuinely expires while the socket is active.
        first._closed = True
        client = RoutedLLMClient(config, credentials={"local": SECRET}, scheduler=first)
        events = collect_events(client)
        errors: list[BaseException] = []

        def call() -> None:
            try:
                client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
            except BaseException as error:  # noqa: BLE001 - capture control exceptions.
                errors.append(error)

        thread = threading.Thread(target=call)
        thread.start()
        assert started.wait(timeout=3)
        time.sleep(0.45)
        replacement = SharedRequestScheduler(path, ttl_seconds=0.3)
        replacement_lease = replacement.acquire_request("local", "demo", _request_policy(limit=1))
        release.set()
        thread.join(timeout=5)
        assert not thread.is_alive()
        assert errors and isinstance(errors[0], LeaseLostError)
        assert not any(row["event"] == "llm_request_completed" for row in events)
        assert not any(
            row["event"] == "llm_request_trace" and row["outcome"] == "success" for row in events
        )
        assert replacement.request_lease_valid(replacement_lease)
        replacement.release_request(replacement_lease)
        replacement.close()
        client.close()


def test_cancelled_shared_slot_wait_rolls_back_budget_and_quota(tmp_path):
    config = LLMConfig.model_validate(
        {
            "providers": {
                "local": {
                    "kind": "fake",
                    "max_retries": 0,
                    "quota_group": "account",
                }
            },
            "models": {"local/demo": {}},
            "routes": routes_for("local/demo"),
            "quotas": {"account": {"requests_per_minute": 1}},
            "budget": {"max_requests": 1},
            "request_policy": {
                "concurrency": {"provider_requests": 1, "global_requests": 1},
                "retry": {"max_retries": 0},
            },
        }
    )
    path = tmp_path / "scheduler.sqlite3"
    holder = SharedRequestScheduler(path)
    policy = resolve_request_policy(config.request_policy)
    held_lease = holder.acquire_request("local", "demo", policy)
    limits = RequestLimits(config, scheduler=holder)
    events: list[tuple[str, dict]] = []
    errors: list[BaseException] = []

    def emit(event: str, **data) -> None:
        events.append((event, data))

    def wait_for_slot() -> None:
        try:
            with limits.attempt("local", 10, emit, model="demo"):
                pytest.fail("cancelled wait unexpectedly acquired a provider slot")
        except BaseException as error:  # noqa: BLE001
            errors.append(error)

    thread = threading.Thread(target=wait_for_slot)
    thread.start()
    deadline = time.monotonic() + 3
    while not any(event == "llm_request_waiting" for event, _ in events):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    limits.cancel()
    thread.join(timeout=3)
    assert not thread.is_alive()
    assert errors and isinstance(errors[0], RequestCancelled)
    assert limits.requests == 0
    assert limits.reserved_tokens == 0
    assert sum(limits._active.values()) == 0
    assert not limits._windows["account"]

    holder.release_request(held_lease)
    second = RequestLimits(config, scheduler=holder)
    with second.attempt("local", 10, emit, model="demo") as reservation:
        assert reservation.tokens == 10
        assert second.requests == 1
        reservation.actual_tokens = 10
    assert second.requests == 1
    assert second.reserved_tokens == 10
    assert holder.request_stats("local", "demo").active_global == 0
    holder.close()


def test_stage13_scheduler_database_is_migrated_with_monotonic_tokens(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE request_leases (
            lease_id TEXT PRIMARY KEY, owner TEXT NOT NULL, pid INTEGER NOT NULL,
            provider TEXT NOT NULL, model TEXT NOT NULL,
            acquired_at REAL NOT NULL, expires_at REAL NOT NULL
        );
        CREATE TABLE task_leases (
            lease_id TEXT PRIMARY KEY, owner TEXT NOT NULL, pid INTEGER NOT NULL,
            category TEXT NOT NULL, project_id TEXT NOT NULL,
            acquired_at REAL NOT NULL, expires_at REAL NOT NULL
        );
        INSERT INTO request_leases VALUES
            ('old', 'old-owner', 1, 'local', 'demo', 1, 2);
        """
    )
    connection.commit()
    connection.close()
    scheduler = SharedRequestScheduler(path)
    connection = sqlite3.connect(path)
    request_columns = {row[1] for row in connection.execute("PRAGMA table_info(request_leases)")}
    task_columns = {row[1] for row in connection.execute("PRAGMA table_info(task_leases)")}
    counter = connection.execute("SELECT value FROM lease_counter WHERE id=1").fetchone()[0]
    connection.close()
    assert "fencing_token" in request_columns
    assert "fencing_token" in task_columns
    assert counter == 0
    lease_one = scheduler.acquire_request(
        "local", "demo", resolve_request_policy(RequestPolicyConfig())
    )
    token_one = scheduler.lease_fencing_token(lease_one)
    scheduler.release_request(lease_one)
    scheduler.close()
    second = SharedRequestScheduler(path)
    lease_two = second.acquire_request(
        "local", "demo", resolve_request_policy(RequestPolicyConfig())
    )
    token_two = second.lease_fencing_token(lease_two)
    assert token_one is not None and token_two is not None and token_two > token_one
    second.close()
