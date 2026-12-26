"""Typed global request policy defaults, validation, overrides and task limits."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from pydantic import ValidationError
from wenyi_core.llm.configuration import LLMConfig
from wenyi_core.llm.limits import RequestLimits, RequestStopped
from wenyi_core.llm.policy import RequestPolicyConfig, resolve_request_policy
from wenyi_core.llm.routing import inference_snapshot

from .model_fixtures import routes_for


def _graph(**extra):
    return LLMConfig.model_validate(
        {
            "providers": {
                "a": {"kind": "fake", "max_retries": 0},
                "b": {"kind": "fake", "max_retries": 0},
            },
            "models": {"a/first": {}, "b/second": {}},
            "routes": routes_for("a/first"),
            **extra,
        }
    )


def test_default_request_policy_has_reasonable_values():
    policy = RequestPolicyConfig()
    assert policy.streaming.enabled is False
    assert policy.streaming.fallback_to_non_stream is True
    assert policy.timeouts.connect_seconds == 20
    assert policy.timeouts.first_byte_seconds == 600
    assert policy.timeouts.first_token_seconds == 300
    assert policy.timeouts.stream_idle_seconds == 180
    assert policy.timeouts.total_request_seconds == 600
    assert policy.timeouts.task_seconds == 3600
    assert policy.concurrency.translation_tasks == 4
    assert policy.concurrency.review_tasks == 2
    assert policy.concurrency.autofix_tasks == 1
    assert policy.concurrency.project_requests == 4
    assert policy.concurrency.global_requests == 8
    assert policy.concurrency.provider_requests == 4
    assert policy.concurrency.model_requests is None
    assert policy.retry.max_retries == 4
    assert policy.retry.backoff_enabled is True
    assert policy.retry.initial_backoff_seconds == 1
    assert policy.retry.backoff_multiplier == 2
    assert policy.retry.max_backoff_seconds == 30
    assert policy.retry.jitter is True
    assert policy.retry.respect_retry_after is True


@pytest.mark.parametrize(
    "bad, match",
    [
        ({"timeouts": {"first_token_seconds": 0}}, "greater than 0"),
        ({"timeouts": {"connect_seconds": -1}}, "greater than 0"),
        ({"timeouts": {"first_token_seconds": 700, "total_request_seconds": 600}}, "cannot exceed"),
        ({"timeouts": {"stream_idle_seconds": 700, "total_request_seconds": 600}}, "cannot exceed"),
        ({"timeouts": {"task_seconds": 30, "total_request_seconds": 600}}, "cannot be shorter"),
        ({"concurrency": {"provider_requests": 0}}, "greater than or equal to 1"),
        ({"concurrency": {"global_requests": 129}}, "less than or equal to 128"),
        ({"retry": {"max_retries": 11}}, "less than or equal to 10"),
        ({"retry": {"backoff_multiplier": 0.5}}, "greater than or equal to 1"),
        ({"streaming": {"enabled": "sometimes"}}, "valid boolean"),
        ({"unexpected": True}, "Extra inputs"),
    ],
)
def test_invalid_request_policy_is_rejected(bad, match):
    with pytest.raises(ValidationError, match=match):
        RequestPolicyConfig.model_validate(bad)


def test_legacy_default_transport_values_are_migrated_but_explicit_overrides_remain():
    migrated = LLMConfig.model_validate(
        {
            "providers": {
                "legacy": {
                    "kind": "openai-compatible",
                    "base_url": "https://example.invalid/v1",
                    "timeout": 600,
                    "max_retries": 4,
                    "stream": False,
                }
            },
            "models": {"legacy/demo": {}},
            "routes": routes_for("legacy/demo"),
        }
    )
    connection = migrated.providers["legacy"]
    assert connection.timeout is None
    assert connection.max_retries is None
    assert connection.stream is None
    assert "timeout" not in migrated.model_dump(mode="json")["providers"]["legacy"]

    explicit = LLMConfig.model_validate(
        {
            "providers": {
                "legacy": {
                    "kind": "openai-compatible",
                    "base_url": "https://example.invalid/v1",
                    "timeout": 45,
                    "max_retries": 0,
                    "stream": True,
                }
            },
            "models": {"legacy/demo": {}},
            "routes": routes_for("legacy/demo"),
        }
    )
    connection = explicit.providers["legacy"]
    assert (connection.timeout, connection.max_retries, connection.stream) == (45, 0, True)


def test_provider_override_precedence_and_effective_policy():
    config = LLMConfig.model_validate(
        {
            "providers": {
                "a": {
                    "kind": "fake",
                    "timeout": 120,
                    "max_retries": 2,
                    "max_concurrency": 3,
                    "policy": {
                        "timeouts": {"first_token_seconds": 40, "stream_idle_seconds": 20},
                        "retry": {"max_retries": 1, "jitter": False},
                        "concurrency": {"provider_requests": 2, "model_requests": 1},
                    },
                },
                "b": {"kind": "fake"},
            },
            "models": {"a/first": {}, "b/second": {}},
            "routes": routes_for("a/first"),
            "request_policy": {
                "streaming": {"enabled": True, "fallback_to_non_stream": False},
                "timeouts": {"total_request_seconds": 600, "first_token_seconds": 300},
                "concurrency": {"provider_requests": 4, "model_requests": 3},
                "retry": {"max_retries": 5, "initial_backoff_seconds": 2},
            },
        }
    )
    effective = resolve_request_policy(config.request_policy, config.providers["a"])
    assert effective.stream is True
    assert effective.first_token_seconds == 40
    assert effective.stream_idle_seconds == 20
    assert effective.total_request_seconds == 120
    assert effective.provider_requests == 2
    assert effective.model_requests == 1
    assert effective.retry.max_retries == 1
    assert effective.retry.jitter is False
    assert effective.retry.initial_backoff_seconds == 2
    default = resolve_request_policy(config.request_policy, config.providers["b"])
    assert default.total_request_seconds == 600
    assert default.provider_requests == 4
    assert default.model_requests == 3
    assert default.retry.max_retries == 5
    assert default.fallback_to_non_stream is False


def test_provider_override_layered_timeout_cannot_exceed_total():
    with pytest.raises(ValidationError, match="cannot exceed total_request_seconds"):
        LLMConfig.model_validate(
            {
                "providers": {
                    "a": {
                        "kind": "fake",
                        "timeout": 60,
                        "policy": {"timeouts": {"first_token_seconds": 61}},
                    }
                },
                "models": {"a/first": {}},
                "routes": routes_for("a/first"),
            }
        )


def test_provider_stream_true_can_override_global_off_and_global_on_with_stream_false_override():
    config = LLMConfig.model_validate(
        {
            "providers": {
                "a": {
                    "kind": "openai-compatible",
                    "base_url": "https://a.invalid/v1",
                    "stream": True,
                },
                "b": {"kind": "openai-compatible", "base_url": "https://b.invalid/v1"},
            },
            "models": {"a/first": {}, "b/second": {}},
            "routes": routes_for("a/first"),
            "request_policy": {"streaming": {"enabled": False}},
        }
    )
    assert resolve_request_policy(config.request_policy, config.providers["a"]).stream is True
    assert resolve_request_policy(config.request_policy, config.providers["b"]).stream is False
    config = LLMConfig.model_validate(
        {
            "providers": {
                "a": {
                    "kind": "openai-compatible",
                    "base_url": "https://a.invalid/v1",
                    "stream": True,
                },
                "b": {
                    "kind": "openai-compatible",
                    "base_url": "https://b.invalid/v1",
                    "stream": False,
                },
            },
            "models": {"a/first": {}, "b/second": {}},
            "routes": routes_for("a/first"),
            "request_policy": {"streaming": {"enabled": True}},
        }
    )
    assert resolve_request_policy(config.request_policy, config.providers["a"]).stream is True
    assert resolve_request_policy(config.request_policy, config.providers["b"]).stream is False


def test_request_policy_does_not_change_inference_cache_identity():
    before = _graph(request_policy={"streaming": {"enabled": False}, "retry": {"max_retries": 0}})
    after = _graph(
        request_policy={
            "streaming": {"enabled": True},
            "timeouts": {"first_token_seconds": 60, "total_request_seconds": 600},
            "concurrency": {"provider_requests": 1, "global_requests": 2},
            "retry": {"max_retries": 7},
        }
    )
    operations = ("translation.body", "review.scan")
    assert inference_snapshot(before, operations) == inference_snapshot(after, operations)


def test_request_task_timeout_stops_future_requests():
    now = [0.0]
    config = _graph(
        request_policy={
            "timeouts": {
                "connect_seconds": 1,
                "first_byte_seconds": 5,
                "first_token_seconds": 5,
                "stream_idle_seconds": 5,
                "total_request_seconds": 10,
                "task_seconds": 10,
            }
        }
    )
    limits = RequestLimits(config, clock=lambda: now[0])
    now[0] = 11
    with pytest.raises(RequestStopped, match="Task timeout"):
        limits.check()


def test_project_and_model_concurrency_limits_emit_waiting_and_release():
    now = [0.0]
    config = _graph(
        request_policy={
            "concurrency": {
                "project_requests": 1,
                "global_requests": 4,
                "provider_requests": 4,
                "model_requests": 1,
            }
        }
    )
    limits = RequestLimits(config, clock=lambda: now[0])
    entered, release, second_entered = Event(), Event(), Event()
    waits: list[str] = []

    def emit(event: str, **data) -> None:
        if event == "llm_request_waiting":
            waits.append(data["reason"])

    def hold() -> None:
        with limits.attempt("a", 10, emit, model="first"):
            entered.set()
            assert release.wait(2)

    def wait_then_enter() -> None:
        with limits.attempt("a", 10, emit, model="first"):
            second_entered.set()

    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(hold)
        assert entered.wait(2)
        second = pool.submit(wait_then_enter)
        deadline = 0
        while not waits and deadline < 100:
            deadline += 1
            Event().wait(0.01)
        assert waits and waits[0] == "project_concurrency"
        assert not second_entered.is_set()
        release.set()
        first.result(timeout=2)
        second.result(timeout=2)
        assert second_entered.is_set()
    assert waits[-1] == "project_concurrency"
    assert limits.reserved_tokens == 20
    assert not any(limits._active.values())
