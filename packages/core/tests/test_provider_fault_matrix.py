"""Deterministic provider fault-injection matrix on real local HTTP/SSE and TCP services."""

from __future__ import annotations

import json
import socket
import threading
import time
from unittest.mock import patch

import pytest
from wenyi_core.llm.limits import RequestCancelled, RequestStopped
from wenyi_core.llm.retrying import ProviderRequestError

from .http_provider_fixture import (
    DONE,
    ProviderHTTPServer,
    chunk,
    collect_events,
    completion,
    error_response,
    event,
    json_response,
    make_client,
    start_sse,
    usage_chunk,
    write_raw,
)
from .network_fault_fixture import LocalTcpFaultProxy

MESSAGES = [{"role": "user", "content": "Hi"}]


def _policy(
    *,
    streaming: bool = False,
    total: float = 0.5,
    connect: float = 0.1,
    first_byte: float | None = None,
    first_token: float | None = None,
    idle: float | None = None,
    max_retries: int = 0,
    backoff: float = 0.005,
    task: float = 10.0,
    fallback: bool = True,
    respect_retry_after: bool = True,
) -> dict:
    first_byte = min(total, total if first_byte is None else first_byte)
    first_token = min(total, total if first_token is None else first_token)
    idle = min(total, total if idle is None else idle)
    connect = min(total, connect)
    return {
        "streaming": {"enabled": streaming, "fallback_to_non_stream": fallback},
        "timeouts": {
            "connect_seconds": connect,
            "first_byte_seconds": first_byte,
            "first_token_seconds": first_token,
            "stream_idle_seconds": idle,
            "total_request_seconds": total,
            "task_seconds": task,
        },
        "retry": {
            "max_retries": max_retries,
            "initial_backoff_seconds": backoff,
            "max_backoff_seconds": backoff,
            "jitter": False,
            "respect_retry_after": respect_retry_after,
        },
    }


def _traces(events: list[dict]) -> list[dict]:
    return [row for row in events if row["event"] == "llm_request_trace"]


def _raw_response(handler, body: bytes, *, content_type: str, status: int = 200) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)
    handler.wfile.flush()


def _server_port(server: ProviderHTTPServer) -> int:
    return int(server.httpd.server_address[1])


def test_n01_high_latency_through_local_tcp_proxy_repeats_successfully():
    def behavior(handler, body):
        json_response(handler, completion("ok"))

    with (
        ProviderHTTPServer(behavior) as server,
        LocalTcpFaultProxy("127.0.0.1", _server_port(server), delay_seconds=0.02) as proxy,
    ):
        client = make_client(proxy.base_url, policy=_policy(total=0.8))
        events = collect_events(client)
        for _ in range(5):
            assert client.complete(MESSAGES, operation="translation.body") == "ok"
    assert len(server.requests) == 5
    assert len(_traces(events)) == 5
    assert all(row["outcome"] == "success" for row in _traces(events))


def test_n02_dropped_response_bytes_never_mark_success():
    def behavior(handler, body):
        json_response(handler, completion("ok"))

    with (
        ProviderHTTPServer(behavior) as server,
        LocalTcpFaultProxy("127.0.0.1", _server_port(server), drop_one_every=13) as proxy,
    ):
        client = make_client(
            proxy.base_url,
            policy=_policy(total=0.12, connect=0.05, first_byte=0.12),
        )
        events = collect_events(client)
        for _ in range(5):
            with pytest.raises(Exception):
                client.complete(MESSAGES, operation="translation.body")
    traces = _traces(events)
    assert len(traces) == 5
    assert all(row["outcome"] == "error" for row in traces)
    assert not any(row["event"] == "llm_request_completed" for row in events)


def test_n03_continuous_packet_loss_times_out_and_recovers_after_restore():
    def behavior(handler, body):
        json_response(handler, completion("recovered"))

    with ProviderHTTPServer(behavior) as server:
        with LocalTcpFaultProxy("127.0.0.1", _server_port(server), drop_response=True) as proxy:
            client = make_client(
                proxy.base_url,
                policy=_policy(total=0.12, connect=0.05, first_byte=0.05),
            )
            events = collect_events(client)
            for _ in range(5):
                with pytest.raises(ProviderRequestError) as caught:
                    client.complete(MESSAGES, operation="translation.body")
                assert caught.value.error_class == "timeout"
                assert caught.value.timeout_phase == "first_byte"
        restored = make_client(server.base_url, policy=_policy(total=0.5))
        assert restored.complete(MESSAGES, operation="translation.body") == "recovered"
    traces = _traces(events)
    assert len(traces) == 5
    assert all(row["timeout_phase"] == "first_byte" for row in traces)


def test_n04_tcp_reset_after_established_connection_is_bounded():
    def behavior(handler, body):
        json_response(handler, completion("ok"))

    with (
        ProviderHTTPServer(behavior) as server,
        LocalTcpFaultProxy(
            "127.0.0.1", _server_port(server), reset_after_response_bytes=24
        ) as proxy,
    ):
        client = make_client(
            proxy.base_url,
            policy=_policy(total=0.3, connect=0.1, first_byte=0.3),
        )
        events = collect_events(client)
        for _ in range(5):
            with pytest.raises(ProviderRequestError) as caught:
                client.complete(MESSAGES, operation="translation.body")
            assert caught.value.error_class == "connection"
    traces = _traces(events)
    assert len(traces) == 5
    assert all(row["outcome"] == "error" for row in traces)


def test_n05_dns_failure_is_classified_and_retry_bounded():
    with patch("socket.getaddrinfo", side_effect=socket.gaierror("local dns fault")):
        client = make_client(
            "http://fault.invalid:1234/v1",
            policy=_policy(total=0.3, connect=0.1, first_byte=0.3, max_retries=1),
        )
        events = collect_events(client)
        for _ in range(5):
            with pytest.raises(ProviderRequestError) as caught:
                client.complete(MESSAGES, operation="translation.body")
            assert caught.value.error_class == "connection"
    assert len(_traces(events)) == 10
    assert len([row for row in events if row["event"] == "llm_retry_wait"]) == 5
    assert not any(row["event"] == "llm_model_failover" for row in events)


def test_n06_unaccepted_connection_hits_connect_timeout_and_is_bounded():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    client = make_client(
        f"http://127.0.0.1:{port}/v1",
        policy=_policy(total=0.3, connect=0.1, first_byte=0.3, max_retries=1),
    )
    events = collect_events(client)
    for _ in range(5):
        with pytest.raises(ProviderRequestError) as caught:
            client.complete(MESSAGES, operation="translation.body")
        assert caught.value.error_class in {"connection", "timeout"}
        assert caught.value.timeout_phase in {None, "connect"}
    assert len(_traces(events)) == 10
    assert len([row for row in events if row["event"] == "llm_retry_exhausted"]) == 5


def test_n07_first_byte_timeout_repeats_without_success():
    def behavior(handler, body):
        time.sleep(0.12)
        json_response(handler, completion("late"))

    with ProviderHTTPServer(behavior) as server:
        client = make_client(
            server.base_url,
            policy=_policy(total=0.2, connect=0.05, first_byte=0.04),
        )
        events = collect_events(client)
        for _ in range(5):
            with pytest.raises(ProviderRequestError) as caught:
                client.complete(MESSAGES, operation="translation.body")
            assert caught.value.error_class == "timeout"
            assert caught.value.timeout_phase == "first_byte"
    traces = _traces(events)
    assert len(traces) == 5
    assert all(row["outcome"] == "error" and row["timeout_phase"] == "first_byte" for row in traces)


def test_n08_first_token_timeout_with_heartbeats_repeats():
    def behavior(handler, body):
        start_sse(handler)
        for _ in range(10):
            time.sleep(0.02)
            write_raw(handler, b": keep-alive\n\n")

    with ProviderHTTPServer(behavior) as server:
        client = make_client(
            server.base_url,
            policy=_policy(streaming=True, total=0.3, first_token=0.05, idle=0.3),
        )
        events = collect_events(client)
        for _ in range(5):
            with pytest.raises(ProviderRequestError) as caught:
                client.complete(MESSAGES, operation="translation.body")
            assert caught.value.error_class == "timeout"
            assert caught.value.timeout_phase == "first_token"
    traces = _traces(events)
    assert len(traces) == 5
    assert all(row["timeout_phase"] == "first_token" for row in traces)
    assert not any(row["event"] == "llm_request_completed" for row in events)


def test_n09_stream_idle_timeout_after_first_token_never_returns_partial():
    def behavior(handler, body):
        start_sse(handler)
        write_raw(handler, event(chunk("partial")))
        time.sleep(0.14)
        write_raw(handler, event(chunk("late")))
        write_raw(handler, event(chunk(finish_reason="stop")))
        write_raw(handler, DONE)

    with ProviderHTTPServer(behavior) as server:
        client = make_client(
            server.base_url,
            policy=_policy(streaming=True, total=0.4, first_token=0.3, idle=0.04),
        )
        events = collect_events(client)
        for _ in range(5):
            with pytest.raises(ProviderRequestError) as caught:
                client.complete(MESSAGES, operation="translation.body")
            assert caught.value.error_class == "timeout"
            assert caught.value.timeout_phase == "stream_idle"
    traces = _traces(events)
    assert len(traces) == 5
    assert all(row["timeout_phase"] == "stream_idle" for row in traces)
    assert not any(row["event"] == "llm_request_completed" for row in events)


def test_n10_stream_disconnect_after_partial_content_repeats_failure():
    def behavior(handler, body):
        start_sse(handler)
        write_raw(handler, event(chunk("partial")))
        # Return without finish_reason or [DONE]: the SSE channel closes incomplete.
        handler.close_connection = True

    with ProviderHTTPServer(behavior) as server:
        client = make_client(
            server.base_url,
            policy=_policy(streaming=True, total=0.4, first_token=0.2, idle=0.2),
        )
        events = collect_events(client)
        for _ in range(5):
            with pytest.raises(ProviderRequestError) as caught:
                client.complete(MESSAGES, operation="translation.body")
            assert caught.value.error_class == "connection"
    traces = _traces(events)
    assert len(traces) == 5
    assert all(row["outcome"] == "error" for row in traces)
    assert not any(row["event"] == "llm_request_completed" for row in events)


def test_n11_utf8_split_across_chunks_is_reassembled_repeatedly():
    def behavior(handler, body):
        start_sse(handler)
        first = event(chunk("你好"))
        write_raw(handler, first[:24])
        time.sleep(0.005)
        write_raw(handler, first[24:])
        write_raw(handler, event(chunk("，世界")))
        final = event(chunk(finish_reason="stop"))
        write_raw(handler, final[:-4])
        time.sleep(0.005)
        write_raw(handler, final[-4:] + DONE)

    with ProviderHTTPServer(behavior) as server:
        client = make_client(
            server.base_url,
            policy=_policy(streaming=True, total=0.5, first_token=0.3, idle=0.3),
        )
        events = collect_events(client)
        for _ in range(5):
            assert client.complete(MESSAGES, operation="translation.body") == "你好，世界"
    assert len(server.requests) == 5
    assert len(_traces(events)) == 5
    assert all(row["outcome"] == "success" for row in _traces(events))
    assert client.usage_summary()["totals"]["usage_unknown_calls"] == 5


def test_n12_malformed_sse_frames_never_mark_success():
    def behavior(handler, body):
        case = len(server.requests) % 3
        start_sse(handler)
        if case == 1:
            write_raw(handler, event(chunk("before")))
            write_raw(handler, b"data: {not-valid-json}\n\n")
            return
        if case == 2:
            write_raw(handler, b": comment-only\n\n")
            return
        write_raw(handler, b'data: {"choices":')

    with ProviderHTTPServer(behavior) as server:
        client = make_client(
            server.base_url,
            policy=_policy(streaming=True, total=0.3, first_token=0.15, idle=0.15),
        )
        events = collect_events(client)
        for _ in range(5):
            with pytest.raises(ProviderRequestError):
                client.complete(MESSAGES, operation="translation.body")
    assert len(server.requests) == 5
    assert len(_traces(events)) == 5
    assert all(row["outcome"] == "error" for row in _traces(events))
    assert not any(row["event"] == "llm_request_completed" for row in events)


def test_n13_invalid_json_body_is_protocol_failure_and_not_retried():
    def behavior(handler, body):
        _raw_response(handler, b"{not-valid-json", content_type="application/json")

    with ProviderHTTPServer(behavior) as server:
        client = make_client(
            server.base_url,
            policy=_policy(total=0.3, max_retries=2),
        )
        events = collect_events(client)
        for _ in range(5):
            with pytest.raises(ProviderRequestError) as caught:
                client.complete(MESSAGES, operation="translation.body")
            assert caught.value.error_class == "protocol"
    assert len(server.requests) == 5
    traces = _traces(events)
    assert len(traces) == 5
    assert all(row["outcome"] == "error" and row["error_class"] == "protocol" for row in traces)


@pytest.mark.parametrize("status", [401, 403])
def test_n14_auth_errors_are_never_retried(status):
    count = 0

    def behavior(handler, body):
        nonlocal count
        count += 1
        error_response(handler, status, "private auth body should not leak")

    with ProviderHTTPServer(behavior) as server:
        client = make_client(server.base_url, policy=_policy(total=0.3, max_retries=3))
        events = collect_events(client)
        for _ in range(5):
            with pytest.raises(ProviderRequestError) as caught:
                client.complete(MESSAGES, operation="translation.body")
            assert caught.value.error_class == "authentication"
            assert caught.value.status_code == status
    assert len(server.requests) == 5 and count == 5
    assert len(_traces(events)) == 5
    assert not any(row["event"] == "llm_retry_wait" for row in events)
    assert "private auth body" not in json.dumps(events, ensure_ascii=False)


def test_n15_retry_after_valid_invalid_and_oversized_is_bounded_by_task_timeout():
    state = {"mode": "valid"}

    def behavior(handler, body):
        if state["mode"] in {"valid", "invalid"}:
            if len(server.requests) % 2 == 1:
                header = "0.015" if state["mode"] == "valid" else "not-a-date"
                error_response(handler, 429, "slow", headers={"Retry-After": header})
            else:
                json_response(handler, completion("ok"))
        else:
            error_response(handler, 429, "slow", headers={"Retry-After": "999"})

    with ProviderHTTPServer(behavior) as server:
        valid = make_client(
            server.base_url,
            policy=_policy(total=0.5, max_retries=1),
        )
        valid_events = collect_events(valid)
        for _ in range(5):
            assert valid.complete(MESSAGES, operation="translation.body") == "ok"
        waits = [row for row in valid_events if row["event"] == "llm_retry_wait"]
        assert len(waits) == 5
        assert all(row["wait_source"] == "server" for row in waits)
        assert all(row["wait_seconds"] == pytest.approx(0.015, abs=0.005) for row in waits)

        state["mode"] = "invalid"
        invalid = make_client(
            server.base_url, policy=_policy(total=0.5, max_retries=1, backoff=0.005)
        )
        invalid_events = collect_events(invalid)
        for _ in range(5):
            assert invalid.complete(MESSAGES, operation="translation.body") == "ok"
        invalid_waits = [row for row in invalid_events if row["event"] == "llm_retry_wait"]
        assert len(invalid_waits) == 5
        assert all(row["wait_source"] == "exponential" for row in invalid_waits)
        assert all(row["wait_seconds"] == pytest.approx(0.005, abs=0.003) for row in invalid_waits)

        state["mode"] = "oversized"
        bounded = make_client(
            server.base_url,
            policy=_policy(total=0.2, connect=0.05, max_retries=1, task=0.25),
        )
        bounded_events = collect_events(bounded)
        started = time.monotonic()
        with pytest.raises(RequestStopped):
            bounded.complete(MESSAGES, operation="translation.body")
        elapsed = time.monotonic() - started
    assert 0.2 <= elapsed < 1.5
    wait = next(row for row in bounded_events if row["event"] == "llm_retry_wait")
    assert wait["wait_seconds"] == 30.0
    assert len(_traces(bounded_events)) == 1
    assert not any(row["event"] == "llm_request_completed" for row in bounded_events)


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_n16_server_errors_are_classified_and_repeat_bounded(status):
    def behavior(handler, body):
        error_response(handler, status, "upstream failed")

    with ProviderHTTPServer(behavior) as server:
        client = make_client(
            server.base_url,
            policy=_policy(total=0.3, max_retries=2, backoff=0.002),
        )
        events = collect_events(client)
        for _ in range(5):
            with pytest.raises(ProviderRequestError) as caught:
                client.complete(MESSAGES, operation="translation.body")
            assert caught.value.error_class == "server"
            assert caught.value.status_code == status
    assert len(server.requests) == 15
    traces = _traces(events)
    assert len(traces) == 15
    assert all(row["outcome"] == "error" and row["error_class"] == "server" for row in traces)
    assert len([row for row in events if row["event"] == "llm_retry_exhausted"]) == 5


def test_n17_endless_stream_is_stopped_by_total_request_timeout():
    def behavior(handler, body):
        start_sse(handler)
        for index in range(30):
            write_raw(handler, event(chunk(f"p{index}")))
            time.sleep(0.01)

    with ProviderHTTPServer(behavior) as server:
        client = make_client(
            server.base_url,
            policy=_policy(streaming=True, total=0.08, first_token=0.08, idle=0.08),
        )
        events = collect_events(client)
        for _ in range(5):
            with pytest.raises(ProviderRequestError) as caught:
                client.complete(MESSAGES, operation="translation.body")
            assert caught.value.error_class == "timeout"
            assert caught.value.timeout_phase == "total_request"
    traces = _traces(events)
    assert len(traces) == 5
    assert all(row["timeout_phase"] == "total_request" for row in traces)
    assert not any(row["event"] == "llm_request_completed" for row in events)


def test_n18_task_cancellation_during_streaming_does_not_retry_or_complete():
    started = threading.Event()
    release = threading.Event()

    def behavior(handler, body):
        started.set()
        release.wait(timeout=5)
        start_sse(handler)
        write_raw(handler, event(chunk("late")))
        write_raw(handler, event(chunk(finish_reason="stop")))
        write_raw(handler, DONE)

    with ProviderHTTPServer(behavior) as server:
        for _ in range(5):
            started.clear()
            release.clear()
            client = make_client(
                server.base_url,
                policy=_policy(streaming=True, total=1.0, max_retries=2),
            )
            events = collect_events(client)
            errors: list[BaseException] = []

            def call() -> None:
                try:
                    client.complete(MESSAGES, operation="translation.body")
                except BaseException as error:  # noqa: BLE001
                    errors.append(error)

            thread = threading.Thread(target=call)
            thread.start()
            assert started.wait(timeout=3)
            client.cancel()
            release.set()
            thread.join(timeout=4)
            assert not thread.is_alive()
            assert errors and isinstance(errors[0], RequestCancelled)
            assert not any(row["event"] == "llm_request_completed" for row in events)
            assert not any(
                row["event"] == "llm_request_trace" and row["outcome"] == "success"
                for row in events
            )
            assert not any(row["event"] == "llm_retry_wait" for row in events)
            client.close()
    assert len(server.requests) == 5


def test_n19_closing_client_during_inflight_request_aborts_without_success():
    started = threading.Event()
    release = threading.Event()

    def behavior(handler, body):
        started.set()
        release.wait(timeout=5)
        json_response(handler, completion("late"))

    with ProviderHTTPServer(behavior) as server:
        for _ in range(5):
            started.clear()
            release.clear()
            client = make_client(
                server.base_url,
                policy=_policy(total=1.0, max_retries=2),
            )
            events = collect_events(client)
            errors: list[BaseException] = []

            def call() -> None:
                try:
                    client.complete(MESSAGES, operation="translation.body")
                except BaseException as error:  # noqa: BLE001
                    errors.append(error)

            thread = threading.Thread(target=call)
            thread.start()
            assert started.wait(timeout=3)
            client.close()
            release.set()
            thread.join(timeout=4)
            assert not thread.is_alive()
            assert errors
            assert not any(row["event"] == "llm_request_completed" for row in events)
            assert not any(
                row["event"] == "llm_request_trace" and row["outcome"] == "success"
                for row in events
            )
            assert not any(row["event"] == "llm_retry_wait" for row in events)
    assert len(server.requests) == 5


def test_abnormal_finish_reason_is_rejected_and_not_retried():
    def behavior(handler, body):
        if body.get("stream"):
            start_sse(handler)
            write_raw(handler, event(chunk("filtered")))
            write_raw(handler, event(chunk(finish_reason="content_filter")))
            write_raw(handler, event(usage_chunk()))
            write_raw(handler, DONE)
        else:
            json_response(handler, completion("filtered", finish_reason="content_filter"))

    with ProviderHTTPServer(behavior) as server:
        clients = [
            make_client(server.base_url, policy=_policy(total=0.3, max_retries=2)),
            make_client(
                server.base_url,
                policy=_policy(streaming=True, total=0.3, max_retries=2),
            ),
        ]
        all_events = []
        for client in clients:
            events = collect_events(client)
            all_events.append(events)
            for _ in range(5):
                with pytest.raises(ProviderRequestError) as caught:
                    client.complete(MESSAGES, operation="translation.body")
                assert caught.value.error_class == "protocol"
    assert len(server.requests) == 10
    for events in all_events:
        traces = _traces(events)
        assert len(traces) == 5
        assert all(row["error_class"] == "protocol" for row in traces)
        assert not any(row["event"] == "llm_retry_wait" for row in events)
        assert not any(row["event"] == "llm_request_completed" for row in events)


def test_task_timeout_stops_active_streaming_and_non_streaming_requests():
    stream_warm = [True]
    nonstream_warm = [True]

    def streaming(handler, body):
        if stream_warm[0]:
            stream_warm[0] = False
            start_sse(handler)
            write_raw(handler, event(chunk("warm", finish_reason="stop")))
            write_raw(handler, DONE)
            return
        start_sse(handler)
        for _ in range(20):
            write_raw(handler, event(chunk("tick")))
            time.sleep(0.03)

    def non_streaming(handler, body):
        if nonstream_warm[0]:
            nonstream_warm[0] = False
            json_response(handler, completion("warm"))
            return
        time.sleep(0.5)
        json_response(handler, completion("late"))

    policy = _policy(
        streaming=True, total=0.8, connect=0.1, first_token=0.8, idle=0.8, max_retries=2, task=1.0
    )
    with ProviderHTTPServer(streaming) as server:
        client = make_client(server.base_url, policy=policy)
        # Warm the lazy HTTP client before starting the short task-budget probe.
        client.limits.started = client.limits.clock() + 10
        assert client.complete(MESSAGES, operation="translation.body") == "warm"
        # Simulate a task that already consumed most of its 1s budget before this call.
        client.limits.started = client.limits.clock() - 0.78
        events = collect_events(client)
        started = time.monotonic()
        with pytest.raises(RequestStopped) as caught:
            client.complete(MESSAGES, operation="translation.body")
        elapsed = time.monotonic() - started
    assert "Task timeout" in str(caught.value)
    assert 0.15 <= elapsed < 0.7
    assert not any(row["event"] == "llm_request_completed" for row in events)
    assert not any(row["event"] == "llm_retry_wait" for row in events)

    non_stream_policy = _policy(
        streaming=False, total=0.8, connect=0.1, first_byte=0.8, max_retries=2, task=1.0
    )
    with ProviderHTTPServer(non_streaming) as server:
        client = make_client(server.base_url, policy=non_stream_policy)
        client.limits.started = client.limits.clock() + 10
        assert client.complete(MESSAGES, operation="translation.body") == "warm"
        client.limits.started = client.limits.clock() - 0.78
        events = collect_events(client)
        started = time.monotonic()
        with pytest.raises(RequestStopped) as caught:
            client.complete(MESSAGES, operation="translation.body")
        elapsed = time.monotonic() - started
    assert "Task timeout" in str(caught.value)
    assert 0.15 <= elapsed < 0.7
    assert not any(row["event"] == "llm_request_completed" for row in events)
    assert not any(row["event"] == "llm_retry_wait" for row in events)

    # Production retries are disabled; a clipped read timeout must still surface as a
    # cooperative stop rather than a provider timeout or a retry wait.
    zero_retry_policy = _policy(
        streaming=False, total=0.8, connect=0.1, first_byte=0.8, max_retries=0, task=1.0
    )
    nonstream_warm[0] = True
    with ProviderHTTPServer(non_streaming) as server:
        client = make_client(server.base_url, policy=zero_retry_policy)
        client.limits.started = client.limits.clock() + 10
        assert client.complete(MESSAGES, operation="translation.body") == "warm"
        client.limits.started = client.limits.clock() - 0.78
        events = collect_events(client)
        started = time.monotonic()
        with pytest.raises(RequestStopped) as caught:
            client.complete(MESSAGES, operation="translation.body")
        elapsed = time.monotonic() - started
    assert "Task timeout" in str(caught.value)
    assert 0.15 <= elapsed < 0.7
    assert not any(row["event"] == "llm_request_completed" for row in events)
    assert not any(row["event"] == "llm_retry_wait" for row in events)


def test_key_combination_timeout_then_retry_success_three_rounds():
    def behavior(handler, body):
        if len(server.requests) % 2 == 1:
            time.sleep(0.12)
            json_response(handler, completion("late"))
        else:
            json_response(handler, completion("recovered"))

    with ProviderHTTPServer(behavior) as server:
        for _ in range(3):
            client = make_client(
                server.base_url,
                policy=_policy(total=0.25, connect=0.05, first_byte=0.04, max_retries=1),
            )
            events = collect_events(client)
            assert client.complete(MESSAGES, operation="translation.body") == "recovered"
            traces = _traces(events)
            assert len(traces) == 2
            assert traces[0]["outcome"] == "error"
            assert traces[0]["timeout_phase"] == "first_byte"
            assert traces[1]["outcome"] == "success"
            assert len([row for row in events if row["event"] == "llm_retry_wait"]) == 1
    assert len(server.requests) == 6


def test_concurrent_faults_three_rounds_then_normal_recovery():
    lock = threading.Lock()
    faults_left = [0]

    def behavior(handler, body):
        with lock:
            fault = faults_left[0] > 0
            if fault:
                faults_left[0] -= 1
        if fault:
            error_response(handler, 503, "transient")
        else:
            json_response(handler, completion("ok"))

    with ProviderHTTPServer(behavior) as server:
        all_results: list[list[str]] = []
        for _ in range(3):
            with lock:
                faults_left[0] = 2
            clients = [
                make_client(
                    server.base_url,
                    policy=_policy(total=0.5, max_retries=3, backoff=0.002),
                )
                for _ in range(4)
            ]
            per_round: list[str] = []

            def call(client) -> None:
                per_round.append(client.complete(MESSAGES, operation="translation.body"))

            threads = [threading.Thread(target=call, args=(client,)) for client in clients]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=10)
            assert all(not thread.is_alive() for thread in threads)
            assert sorted(per_round) == ["ok", "ok", "ok", "ok"]
            all_results.append(per_round)
        normal = make_client(server.base_url, policy=_policy(total=0.5))
        assert normal.complete(MESSAGES, operation="translation.body") == "ok"
    assert len(all_results) == 3
    assert len(server.requests) == 3 * (4 + 2) + 1
