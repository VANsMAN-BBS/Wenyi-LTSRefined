"""Real local HTTP/SSE protocol tests for layered timeouts, retries and tracing."""

from __future__ import annotations

import json
import time

import pytest
from wenyi_core.llm.retrying import ProviderRequestError

from .http_provider_fixture import (
    DONE,
    SECRET,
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
    wait_for_trace,
    write_raw,
)


def test_non_streaming_success_records_timings_usage_and_trace():
    def behavior(handler, body):
        assert body["stream"] is False
        json_response(handler, completion("Hello"))

    with ProviderHTTPServer(behavior) as server:
        client = make_client(server.base_url)
        events = collect_events(client)
        assert (
            client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
            == "Hello"
        )
        assert len(server.requests) == 1
    assert client.usage_summary()["totals"]["total_tokens"] == 15
    completed = next(row for row in events if row["event"] == "llm_request_completed")
    trace = wait_for_trace(events)
    assert trace["outcome"] == "success"
    assert trace["error_class"] if "error_class" in trace else True
    assert trace["http_status"] == 200
    assert trace["finish_reason"] == "stop"
    assert trace["streaming"] is False
    assert trace["persisted"] is True
    assert trace["input_tokens"] == 10 and trace["output_tokens"] == 5
    assert trace["connect_ms"] is not None
    assert trace["first_byte_ms"] is not None
    assert trace["total_ms"] is not None
    assert trace["call_id"] == completed["call_id"]
    assert trace["attempt_id"] and trace["request_id"]
    assert SECRET not in json.dumps(events, ensure_ascii=False)


def test_streaming_reasoning_token_satisfies_first_token_and_visible_token_is_later():
    def behavior(handler, body):
        assert body["stream"] is True
        assert body["stream_options"] == {"include_usage": True}
        start_sse(handler)
        write_raw(handler, event(chunk(reasoning="thinking")))
        time.sleep(0.25)
        write_raw(handler, event(chunk("visible")))
        write_raw(handler, event(chunk(finish_reason="stop")))
        write_raw(handler, event(usage_chunk()))
        write_raw(handler, DONE)

    policy = {
        "streaming": {"enabled": True},
        "timeouts": {
            "connect_seconds": 1,
            "first_byte_seconds": 1,
            "first_token_seconds": 0.5,
            "stream_idle_seconds": 1,
            "total_request_seconds": 2,
            "task_seconds": 10,
        },
        "retry": {"max_retries": 0},
    }
    with ProviderHTTPServer(behavior) as server:
        client = make_client(server.base_url, policy=policy)
        events = collect_events(client)
        result = client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
    assert result == "visible"
    trace = wait_for_trace(events)
    assert trace["streaming"] is True
    assert trace["outcome"] == "success"
    assert trace["finish_reason"] == "stop"
    assert trace["first_token_ms"] is not None
    assert trace["first_visible_token_ms"] is not None
    assert trace["first_token_ms"] < trace["first_visible_token_ms"]
    assert client.usage_summary()["totals"]["total_tokens"] == 15


def test_heartbeat_comments_do_not_count_as_first_token():
    def behavior(handler, body):
        start_sse(handler)
        for _ in range(8):
            time.sleep(0.05)
            write_raw(handler, b": keep-alive\n\n")
        write_raw(handler, event(chunk("too late")))
        write_raw(handler, event(chunk(finish_reason="stop")))
        write_raw(handler, DONE)

    policy = {
        "streaming": {"enabled": True},
        "timeouts": {
            "connect_seconds": 1,
            "first_byte_seconds": 1,
            "first_token_seconds": 0.2,
            "stream_idle_seconds": 1,
            "total_request_seconds": 2,
            "task_seconds": 10,
        },
        "retry": {"max_retries": 0},
    }
    with ProviderHTTPServer(behavior) as server:
        client = make_client(server.base_url, policy=policy)
        events = collect_events(client)
        started = time.monotonic()
        with pytest.raises(ProviderRequestError) as caught:
            client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
        elapsed = time.monotonic() - started
    assert elapsed < 1.2
    assert "error_type=timeout" in str(caught.value)
    failed = next(row for row in events if row["event"] == "llm_request_failed")
    assert failed["error_class"] == "timeout"
    assert failed["timeout_phase"] == "first_token"
    trace = wait_for_trace(events)
    assert trace["error_class"] == "timeout"
    assert trace["timeout_phase"] == "first_token"
    assert trace["outcome"] == "error"
    assert trace["first_token_ms"] is None if "first_token_ms" in trace else True


def test_stream_idle_timeout_after_first_token_does_not_return_partial_text():
    def behavior(handler, body):
        start_sse(handler)
        write_raw(handler, event(chunk("partial")))
        time.sleep(0.45)
        write_raw(handler, event(chunk("never")))

    policy = {
        "streaming": {"enabled": True},
        "timeouts": {
            "connect_seconds": 1,
            "first_byte_seconds": 1,
            "first_token_seconds": 1,
            "stream_idle_seconds": 0.15,
            "total_request_seconds": 2,
            "task_seconds": 10,
        },
        "retry": {"max_retries": 0},
    }
    with ProviderHTTPServer(behavior) as server:
        client = make_client(server.base_url, policy=policy)
        events = collect_events(client)
        started = time.monotonic()
        with pytest.raises(ProviderRequestError) as caught:
            client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
        elapsed = time.monotonic() - started
    assert elapsed < 1.0
    assert "error_type=timeout" in str(caught.value)
    trace = wait_for_trace(events)
    assert trace["timeout_phase"] == "stream_idle"
    failed = next(row for row in events if row["event"] == "llm_request_failed")
    assert failed["error_class"] == "timeout"
    assert failed["timeout_phase"] == "stream_idle"
    # No completed event proves partial deltas are not exposed as a successful result.
    assert not any(row["event"] == "llm_request_completed" for row in events)
    assert not any(
        row["event"] == "llm_request_trace" and row["outcome"] == "success" for row in events
    )


def test_first_byte_timeout_is_distinct_from_connect_timeout():
    def behavior(handler, body):
        time.sleep(0.25)
        json_response(handler, completion())

    policy = {
        "timeouts": {
            "connect_seconds": 1,
            "first_byte_seconds": 0.1,
            "first_token_seconds": 1,
            "stream_idle_seconds": 1,
            "total_request_seconds": 2,
            "task_seconds": 10,
        },
        "retry": {"max_retries": 0},
    }
    with ProviderHTTPServer(behavior) as server:
        client = make_client(server.base_url, policy=policy)
        events = collect_events(client)
        with pytest.raises(ProviderRequestError) as caught:
            client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
    assert "error_type=timeout" in str(caught.value)
    failed = next(row for row in events if row["event"] == "llm_request_failed")
    assert failed["error_class"] == "timeout"
    assert failed["timeout_phase"] == "first_byte"
    trace = wait_for_trace(events)
    assert trace["timeout_phase"] == "first_byte"


def test_streaming_multiframe_utf8_split_and_missing_usage():
    def behavior(handler, body):
        start_sse(handler)
        first = event(chunk("你好"))
        # Split a multi-byte UTF-8 character and a frame across actual socket writes.
        write_raw(handler, first[:26])
        time.sleep(0.03)
        write_raw(handler, first[26:])
        write_raw(handler, event(chunk("，世界")))
        final = event(chunk(finish_reason="stop"))
        write_raw(handler, final[:10])
        time.sleep(0.03)
        write_raw(handler, final[10:] + DONE)

    policy = {"streaming": {"enabled": True}}
    with ProviderHTTPServer(behavior) as server:
        client = make_client(server.base_url, policy=policy)
        events = collect_events(client)
        result = client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
    assert result == "你好，世界"
    summary = client.usage_summary()["totals"]
    assert summary["calls"] == 1
    assert summary["usage_unknown_calls"] == 1
    trace = wait_for_trace(events)
    assert trace["outcome"] == "success"
    assert trace["chunks_received"] >= 2


def test_stream_json_ignored_fallback_policy():
    def behavior(handler, body):
        json_response(handler, completion("Fallback JSON"))

    with ProviderHTTPServer(behavior) as server:
        disabled = make_client(
            server.base_url,
            policy={"streaming": {"enabled": True, "fallback_to_non_stream": False}},
        )
        with pytest.raises(ProviderRequestError):
            disabled.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
        disabled_events = collect_events(disabled)
        # Re-run with events to check the unified protocol class; still no non-stream retry.
        with pytest.raises(ProviderRequestError):
            disabled.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
        failed = next(row for row in disabled_events if row["event"] == "llm_request_failed")
        assert failed["error_class"] == "protocol"
        enabled = make_client(server.base_url, policy={"streaming": {"enabled": True}})
        assert (
            enabled.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
            == "Fallback JSON"
        )
    assert len(server.requests) == 3


def test_total_request_timeout_stops_long_stream():
    def behavior(handler, body):
        start_sse(handler)
        for index in range(12):
            time.sleep(0.05)
            write_raw(handler, event(chunk(f"part{index}")))
        write_raw(handler, event(chunk(finish_reason="stop")))
        write_raw(handler, DONE)

    policy = {
        "streaming": {"enabled": True},
        "timeouts": {
            "connect_seconds": 0.2,
            "first_byte_seconds": 0.2,
            "first_token_seconds": 0.2,
            "stream_idle_seconds": 0.25,
            "total_request_seconds": 0.25,
            "task_seconds": 2,
        },
        "retry": {"max_retries": 0},
    }
    with ProviderHTTPServer(behavior) as server:
        client = make_client(server.base_url, policy=policy)
        events = collect_events(client)
        started = time.monotonic()
        with pytest.raises(ProviderRequestError):
            client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
        elapsed = time.monotonic() - started
    assert elapsed < 1.0
    failed = next(row for row in events if row["event"] == "llm_request_failed")
    assert failed["error_class"] == "timeout"
    assert failed["timeout_phase"] == "total_request"
    assert not any(row["event"] == "llm_request_completed" for row in events)


def test_connection_failure_is_classified_and_bounded_retry_applies():
    def behavior(handler, body):
        json_response(handler, completion("ok"))

    with ProviderHTTPServer(behavior) as server:
        base_url = server.base_url
    # The local server is now closed, so connecting is refused.
    client = make_client(
        base_url,
        policy={
            "retry": {
                "max_retries": 1,
                "initial_backoff_seconds": 0.01,
                "max_backoff_seconds": 0.02,
                "jitter": False,
            }
        },
    )
    events = collect_events(client)
    with pytest.raises(ProviderRequestError):
        client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
    failed = next(row for row in events if row["event"] == "llm_request_failed")
    assert failed["error_class"] == "connection"
    assert any(row["event"] == "llm_retry_wait" for row in events)
    assert sum(1 for row in events if row["event"] == "llm_request_trace") == 2


def test_trace_events_persist_without_prompt_content_or_credentials(tmp_path):
    from wenyi_core.storage.file import FileStorage

    def behavior(handler, body):
        start_sse(handler)
        write_raw(handler, event(chunk("PRIVATE_RESPONSE_TEXT")))
        write_raw(handler, event(chunk(finish_reason="stop")))
        write_raw(handler, event(usage_chunk()))
        write_raw(handler, DONE)

    prompt = "PRIVATE_PROMPT_TEXT_SHOULD_NOT_APPEAR"
    with ProviderHTTPServer(behavior) as server:
        client = make_client(
            server.base_url,
            policy={"streaming": {"enabled": True}, "retry": {"max_retries": 0}},
        )
        store = FileStorage(str(tmp_path))
        client.set_event_sink(store.log_event)
        assert (
            client.complete([{"role": "user", "content": prompt}], operation="translation.body")
            == "PRIVATE_RESPONSE_TEXT"
        )
    traces = store.list_events(event_type="llm_request_trace")
    assert len(traces) == 1
    persisted = [row for row in traces if row.get("outcome") == "success"]
    assert len(persisted) >= 1
    [trace] = persisted[-1:]
    assert trace["operation"] == "translation.body"
    assert trace["streaming"] is True
    assert trace["first_token_ms"] is not None
    assert trace["persisted"] is True
    encoded = json.dumps(traces, ensure_ascii=False)
    assert prompt not in encoded
    assert "PRIVATE_RESPONSE_TEXT" not in encoded
    assert SECRET not in encoded


def test_stream_unsupported_http_error_falls_back_once_to_non_stream():
    def behavior(handler, body):
        if body.get("stream"):
            error_response(
                handler,
                400,
                "stream is not supported by this gateway",
                code="unsupported_parameter",
            )
            return
        json_response(handler, completion("Non-stream"))

    with ProviderHTTPServer(behavior) as server:
        client = make_client(server.base_url, policy={"streaming": {"enabled": True}})
        events = collect_events(client)
        result = client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
    assert result == "Non-stream"
    assert [row["body"]["stream"] for row in server.requests] == [True, False]
    assert any(row["event"] == "llm_stream_fallback" for row in events)
    assert not any(row["event"] == "llm_retry_wait" for row in events)


def test_streaming_value_error_from_unparseable_sse_is_not_success():
    def behavior(handler, body):
        start_sse(handler)
        write_raw(handler, event(chunk("before")))
        write_raw(handler, b"data: {not-valid-json}\n\n")

    policy = {"streaming": {"enabled": True}}
    with ProviderHTTPServer(behavior) as server:
        client = make_client(server.base_url, policy=policy)
        events = collect_events(client)
        with pytest.raises(Exception):
            client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
    assert not any(row["event"] == "llm_request_completed" for row in events)


def test_retry_policy_never_retries_auth_errors():
    def behavior(handler, body):
        error_response(handler, 401, "bad key")

    with ProviderHTTPServer(behavior) as server:
        client = make_client(
            server.base_url,
            policy={"retry": {"max_retries": 4, "initial_backoff_seconds": 0.01}},
        )
        events = collect_events(client)
        with pytest.raises(ProviderRequestError):
            client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
    assert len(server.requests) == 1
    failed = next(row for row in events if row["event"] == "llm_request_failed")
    assert failed["error_class"] == "authentication"
    assert failed["status_code"] == 401


def test_retry_policy_respects_retry_after_and_bounded_attempts():
    def behavior(handler, body):
        error_response(handler, 429, "slow down", headers={"Retry-After": "0.12"})

    with ProviderHTTPServer(behavior) as server:
        client = make_client(
            server.base_url,
            policy={
                "streaming": {"enabled": True},
                "retry": {
                    "max_retries": 2,
                    "initial_backoff_seconds": 5,
                    "max_backoff_seconds": 10,
                    "jitter": False,
                    "respect_retry_after": True,
                },
            },
        )
        events = collect_events(client)
        started = time.monotonic()
        with pytest.raises(ProviderRequestError) as caught:
            client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
        elapsed = time.monotonic() - started
    assert len(server.requests) == 3
    assert elapsed >= 0.2
    assert elapsed < 2.5
    waits = [row for row in events if row["event"] == "llm_retry_wait"]
    assert len(waits) == 2
    assert all(
        row["wait_source"] == "server" and row["wait_seconds"] == pytest.approx(0.12, abs=0.01)
        for row in waits
    )
    assert sum(1 for row in events if row["event"] == "llm_request_trace") == 3
    assert "error_type=http_429" in str(caught.value)


def test_retry_policy_respect_retry_after_disabled_uses_configured_backoff():
    def behavior(handler, body):
        if not server.requests or len(server.requests) == 1:
            error_response(handler, 503, "busy", headers={"Retry-After": "30"})
        else:
            json_response(handler, completion("ok"))

    with ProviderHTTPServer(behavior) as server:
        client = make_client(
            server.base_url,
            policy={
                "retry": {
                    "max_retries": 1,
                    "initial_backoff_seconds": 0.05,
                    "max_backoff_seconds": 0.1,
                    "jitter": False,
                    "respect_retry_after": False,
                }
            },
        )
        events = collect_events(client)
        started = time.monotonic()
        assert (
            client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
            == "ok"
        )
        elapsed = time.monotonic() - started
    assert len(server.requests) == 2
    assert elapsed < 1
    wait = next(row for row in events if row["event"] == "llm_retry_wait")
    assert wait["wait_source"] == "exponential"
    assert wait["wait_seconds"] == pytest.approx(0.05, abs=0.01)


def test_context_limit_error_is_classified_and_not_retried():
    def behavior(handler, body):
        error_response(
            handler,
            400,
            "context too long",
            code="context_length_exceeded",
        )

    with ProviderHTTPServer(behavior) as server:
        client = make_client(server.base_url, policy={"retry": {"max_retries": 3}})
        events = collect_events(client)
        with pytest.raises(ProviderRequestError):
            client.complete([{"role": "user", "content": "Hi"}], operation="translation.body")
    assert len(server.requests) == 1
    failed = next(row for row in events if row["event"] == "llm_request_failed")
    assert failed["error_class"] == "context_limit"
    assert not any(row["event"].startswith("llm_retry_") for row in events)
