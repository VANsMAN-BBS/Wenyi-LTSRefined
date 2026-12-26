"""Cross-client concurrency scheduling and crash-safe lease tests."""

from __future__ import annotations

import sqlite3
import threading
import time

import pytest
from wenyi_core.llm.configuration import LLMConfig
from wenyi_core.llm.limits import RequestCancelled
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


def _config(
    base_url: str,
    *,
    provider_requests: int = 4,
    global_requests: int = 8,
    project_requests: int = 4,
    translation_tasks: int = 4,
    review_tasks: int = 2,
    autofix_tasks: int = 1,
    max_retries: int = 0,
) -> LLMConfig:
    return LLMConfig.model_validate(
        {
            "providers": {
                "local": {
                    "kind": "openai-compatible",
                    "base_url": base_url,
                    "max_retries": max_retries,
                }
            },
            "models": {"local/demo": {}},
            "routes": routes_for("local/demo"),
            "request_policy": {
                "concurrency": {
                    "provider_requests": provider_requests,
                    "global_requests": global_requests,
                    "project_requests": project_requests,
                    "translation_tasks": translation_tasks,
                    "review_tasks": review_tasks,
                    "autofix_tasks": autofix_tasks,
                }
            },
        }
    )


def _client(config: LLMConfig, scheduler: SharedRequestScheduler) -> RoutedLLMClient:
    return RoutedLLMClient(config, credentials={"local": SECRET}, scheduler=scheduler)


def test_provider_concurrency_is_shared_across_clients(tmp_path):
    def behavior(handler, body):
        time.sleep(0.15)
        json_response(handler, completion("ok"))

    scheduler_path = tmp_path / "provider_scheduler.sqlite3"
    with ProviderHTTPServer(behavior) as server:
        config = _config(server.base_url, provider_requests=1)
        first = _client(config, SharedRequestScheduler(scheduler_path))
        second = _client(config, SharedRequestScheduler(scheduler_path))
        first_events, second_events = collect_events(first), collect_events(second)
        results: list[str] = []
        started = time.monotonic()

        def call(client: RoutedLLMClient) -> None:
            results.append(
                client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
            )

        threads = [
            threading.Thread(target=call, args=(first,)),
            threading.Thread(target=call, args=(second,)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)
        elapsed = time.monotonic() - started
    assert results == ["ok", "ok"]
    assert server.max_active == 1
    assert elapsed >= 0.27
    waits = [
        row
        for events in (first_events, second_events)
        for row in events
        if row["event"] == "llm_request_waiting"
    ]
    assert any(row["reason"] == "provider_concurrency" for row in waits)
    traces = [
        row
        for events in (first_events, second_events)
        for row in events
        if row["event"] == "llm_request_trace"
    ]
    assert len(traces) == 2
    assert all(row["outcome"] == "success" for row in traces)
    # Every lease was released after both tasks finished.
    connection = sqlite3.connect(scheduler_path)
    assert connection.execute("SELECT COUNT(*) FROM request_leases").fetchone()[0] == 0
    connection.close()


def test_global_and_model_concurrency_limits_are_enforced_across_clients(tmp_path):
    def behavior(handler, body):
        time.sleep(0.08)
        json_response(handler, completion("ok"))

    scheduler_path = tmp_path / "scheduler.sqlite3"
    with ProviderHTTPServer(behavior) as server:
        config = _config(server.base_url, provider_requests=4, global_requests=1)
        clients = [_client(config, SharedRequestScheduler(scheduler_path)) for _ in range(2)]
        threads = [
            threading.Thread(
                target=client.complete,
                args=([{"role": "user", "content": "Hi"}],),
                kwargs={"operation": "translation.body"},
            )
            for client in clients
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)
    assert server.max_active == 1
    # The second request acquired its lease only after the first released.
    assert len(server.requests) == 2


def test_task_slots_are_shared_and_autofix_uses_its_own_category(tmp_path):
    config = LLMConfig.model_validate(
        {
            "providers": {"local": {"kind": "fake", "max_retries": 0}},
            "models": {"local/demo": {}},
            "routes": routes_for("local/demo"),
            "request_policy": {
                "concurrency": {"translation_tasks": 1, "review_tasks": 1, "autofix_tasks": 1}
            },
        }
    )
    scheduler_path = tmp_path / "scheduler.sqlite3"
    client_a = _client(config, SharedRequestScheduler(scheduler_path))
    client_b = _client(config, SharedRequestScheduler(scheduler_path))
    client_c = _client(config, SharedRequestScheduler(scheduler_path))
    events_b: list[dict] = []
    client_b.set_event_sink(lambda event, **data: events_b.append({"event": event, **data}))
    first_entered = threading.Event()
    release_first = threading.Event()
    second_entered = threading.Event()

    def hold(client: RoutedLLMClient, kind: str, entered: threading.Event) -> None:
        with client.task_scope(kind):
            entered.set()
            release_first.wait(timeout=3)

    first = threading.Thread(target=hold, args=(client_a, "translation", first_entered))
    first.start()
    assert first_entered.wait(timeout=2)
    second = threading.Thread(target=hold, args=(client_b, "translation", second_entered))
    second.start()
    deadline = time.monotonic() + 2
    while not any(row["event"] == "llm_task_waiting" for row in events_b):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert not second_entered.is_set()
    # A different category is not blocked by the translation slot.
    entered_review = threading.Event()
    with client_c.task_scope("review"):
        entered_review.set()
    assert entered_review.is_set()
    release_first.set()
    first.join(timeout=3)
    second.join(timeout=3)
    assert second_entered.is_set()
    assert any(row["event"] == "llm_task_acquired" for row in events_b)
    connection = sqlite3.connect(scheduler_path)
    assert connection.execute("SELECT COUNT(*) FROM task_leases").fetchone()[0] == 0
    connection.close()


def test_expired_lease_from_dead_process_is_reclaimed(tmp_path):
    scheduler_path = tmp_path / "scheduler.sqlite3"
    scheduler = SharedRequestScheduler(scheduler_path, ttl_seconds=1)
    # Simulate a crashed process that left an expired lease behind without releasing it.
    connection = sqlite3.connect(scheduler_path)
    connection.execute(
        "INSERT INTO request_leases "
        "(lease_id, owner, pid, provider, model, acquired_at, expires_at) "
        "VALUES ('dead-lease', '999999:dead', 999999, 'local', 'demo', ?, ?)",
        (time.time() - 60, time.time() - 5),
    )
    connection.commit()
    connection.close()
    acquired = scheduler.acquire_request("local", "demo", _policy(provider_requests=1))
    assert acquired != "dead-lease"
    scheduler.release_request(acquired)
    assert scheduler.request_stats("local", "demo").active_global == 0
    connection = sqlite3.connect(scheduler_path)
    assert (
        connection.execute(
            "SELECT COUNT(*) FROM request_leases WHERE lease_id='dead-lease'"
        ).fetchone()[0]
        == 0
    )
    connection.close()


def _policy(*, provider_requests: int = 1):
    from wenyi_core.llm.policy import RequestPolicyConfig, resolve_request_policy

    policy = RequestPolicyConfig.model_validate(
        {"concurrency": {"provider_requests": provider_requests}}
    )
    return resolve_request_policy(policy)


def test_cancelled_wait_does_not_leak_lease(tmp_path):
    scheduler_path = tmp_path / "scheduler.sqlite3"
    scheduler = SharedRequestScheduler(scheduler_path)
    holder = SharedRequestScheduler(scheduler_path)
    lease = holder.acquire_request("local", "demo", _policy(provider_requests=1))
    cancelled = False

    def should_cancel() -> bool:
        nonlocal cancelled
        cancelled = True
        return cancelled

    with pytest.raises(RequestCancelled):
        scheduler.acquire_request(
            "local", "demo", _policy(provider_requests=1), should_cancel=should_cancel
        )
    assert scheduler.request_stats("local", "demo").active_global == 1
    holder.release_request(lease)
    assert scheduler.request_stats("local", "demo").active_global == 0


def test_heartbeat_renews_an_active_lease_beyond_ttl(tmp_path):
    scheduler_path = tmp_path / "scheduler.sqlite3"
    scheduler = SharedRequestScheduler(scheduler_path, ttl_seconds=1)
    lease = scheduler.acquire_request("local", "demo", _policy(provider_requests=1))
    connection = sqlite3.connect(scheduler_path)
    first_expiry = connection.execute(
        "SELECT expires_at FROM request_leases WHERE lease_id=?", (lease,)
    ).fetchone()[0]
    connection.close()
    time.sleep(0.7)
    connection = sqlite3.connect(scheduler_path)
    renewed = connection.execute(
        "SELECT expires_at FROM request_leases WHERE lease_id=?", (lease,)
    ).fetchone()
    connection.close()
    assert renewed is not None
    assert renewed[0] > first_expiry
    scheduler.release_request(lease)
