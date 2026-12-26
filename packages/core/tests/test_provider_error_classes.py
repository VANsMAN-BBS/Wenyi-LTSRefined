"""Unified error classes and retry policy gates."""

from __future__ import annotations

from types import SimpleNamespace

import httpx2
import pytest
from openai import APIStatusError
from wenyi_core.llm.errors import describe_provider_failure
from wenyi_core.llm.json_parser import JsonParseError
from wenyi_core.llm.policy import RetryPolicyConfig
from wenyi_core.llm.retrying import (
    EmptyResponseError,
    InterruptedStreamError,
    ProviderProtocolError,
    ProviderTimeoutError,
    TruncatedResponseError,
    retry_reason,
)


def _status_error(status: int, *, code: str | None = None) -> APIStatusError:
    request = httpx2.Request("POST", "https://example.invalid/v1/chat/completions")
    body = {"error": {"code": code or "error", "message": "private body text"}}
    return APIStatusError(
        "private provider message",
        response=httpx2.Response(status, request=request),
        body=body,
    )


@pytest.mark.parametrize(
    "error, expected_class, expected_category, expected_phase",
    [
        (_status_error(401), "authentication", "authentication_failed", None),
        (_status_error(403), "authentication", "permission_denied", None),
        (_status_error(429), "rate_limit", "rate_limited", None),
        (_status_error(500), "server", "provider_unavailable", None),
        (_status_error(503), "server", "provider_unavailable", None),
        (
            _status_error(400, code="context_length_exceeded"),
            "context_limit",
            "context_limit",
            None,
        ),
        (ProviderTimeoutError("first_token", 1.0), "timeout", "timeout", "first_token"),
        (ProviderProtocolError("bad sse"), "protocol", "protocol_error", None),
        (JsonParseError("bad json"), "protocol", "invalid_json", None),
        (EmptyResponseError("empty"), "empty_response", "empty_response", None),
        (TruncatedResponseError("cut"), "truncated_response", "truncated_response", None),
        (InterruptedStreamError("cut stream"), "connection", "connection_failed", None),
        (RuntimeError("PRIVATE_SECRET"), "unknown", "unknown_error", None),
    ],
)
def test_errors_map_to_unified_classes_without_copying_raw_text(
    error, expected_class, expected_category, expected_phase
):
    failure = describe_provider_failure(error)
    assert (failure.error_class, failure.category) == (expected_class, expected_category)
    assert failure.timeout_phase == expected_phase
    assert "PRIVATE_SECRET" not in failure.message
    assert "private provider message" not in failure.message
    assert "private body text" not in failure.message


def test_retry_policy_error_type_gates_are_enforced():
    disabled_all = RetryPolicyConfig(
        retry_connection_errors=False,
        retry_timeout_errors=False,
        retry_rate_limits=False,
        retry_server_errors=False,
        retry_empty_responses=False,
    )
    assert retry_reason(ConnectionError("x"), policy=disabled_all) is None
    assert retry_reason(TimeoutError("x"), policy=disabled_all) is None
    assert retry_reason(_status_error(429), policy=disabled_all) is None
    assert retry_reason(_status_error(503), policy=disabled_all) is None
    assert retry_reason(EmptyResponseError("x"), policy=disabled_all) is None

    enabled = RetryPolicyConfig()
    assert retry_reason(ConnectionError("x"), policy=enabled) == "connection"
    assert retry_reason(TimeoutError("x"), policy=enabled) == "timeout"
    assert retry_reason(_status_error(429), policy=enabled) == "http_429"
    assert retry_reason(_status_error(503), policy=enabled) == "http_503"
    assert retry_reason(EmptyResponseError("x"), policy=enabled) == "empty_response"
    # Permanent categories ignore policy toggles.
    assert retry_reason(_status_error(401), policy=enabled) is None
    assert retry_reason(_status_error(403), policy=enabled) is None
    assert retry_reason(_status_error(413), policy=enabled) is None
    assert retry_reason(ProviderProtocolError("bad"), policy=enabled) is None


def test_retry_policy_backoff_schedule_is_bounded_and_optional():
    from wenyi_core.llm.retrying import wait_for_provider_retry

    state = SimpleNamespace(
        outcome=SimpleNamespace(exception=lambda: ConnectionError("x")),
        attempt_number=3,
    )
    bounded = RetryPolicyConfig(
        initial_backoff_seconds=2,
        backoff_multiplier=2,
        max_backoff_seconds=5,
        jitter=False,
    )
    assert wait_for_provider_retry(state, policy=bounded) == 5
    disabled = RetryPolicyConfig(backoff_enabled=False)
    assert wait_for_provider_retry(state, policy=disabled) == 0
    jittered = RetryPolicyConfig(
        initial_backoff_seconds=2,
        backoff_multiplier=2,
        max_backoff_seconds=5,
        jitter=True,
    )
    for _ in range(20):
        wait = wait_for_provider_retry(state, policy=jittered)
        assert 0 <= wait <= 5


def test_retry_after_header_is_preferred_when_enabled():
    from wenyi_core.llm.retrying import wait_for_provider_retry

    error = _status_error(429)
    error.response.headers["Retry-After"] = "12"
    state = SimpleNamespace(
        outcome=SimpleNamespace(exception=lambda: error),
        attempt_number=1,
    )
    policy = RetryPolicyConfig(initial_backoff_seconds=1, max_backoff_seconds=2)
    assert wait_for_provider_retry(state, policy=policy) == 12
    ignored = RetryPolicyConfig(
        initial_backoff_seconds=1,
        max_backoff_seconds=2,
        jitter=False,
        respect_retry_after=False,
    )
    assert wait_for_provider_retry(state, policy=ignored) == 1
