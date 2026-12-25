"""Offline scripted provider scenarios for Stage 5 reliability tests.

``ScriptedFakeClient`` extends the existing :class:`FakeClient` used by workflow tests.
``ScriptedFakeProvider`` extends :class:`FakeProvider` so the real provider retry
classification and retry budget run without any network, SDK or credential. Every
scenario is deterministic and records each attempt.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Any

from wenyi_core.llm.providers.fake import FakeClient, FakeProvider, preset_model
from wenyi_core.llm.retrying import (
    EmptyResponseError,
    ProviderRequestError,
    TruncatedResponseError,
)
from wenyi_core.llm.transport import RequestContext

SCENARIOS = (
    "normal",
    "delay",
    "timeout",
    "connection_drop",
    "empty_response",
    "truncated_response",
    "invalid_json",
    "rate_limit_429",
    "server_error_5xx",
    "response_lost",
)

# Scenarios that raise a classified ProviderRequestError at the adapter boundary.
_REQUEST_ERROR_SPECS: dict[str, dict[str, Any]] = {
    "timeout": {
        "error_type": "timeout",
        "status_code": None,
        "reason": "timeout",
        "resumable": True,
    },
    "connection_drop": {
        "error_type": "connection_dropped",
        "status_code": None,
        "reason": "connection",
        "resumable": True,
    },
    "rate_limit_429": {
        "error_type": "rate_limit",
        "status_code": 429,
        "reason": "rate_limited",
        "resumable": True,
    },
    "server_error_5xx": {
        "error_type": "server_error",
        "status_code": 503,
        "reason": "http_503",
        "resumable": True,
    },
    "response_lost": {
        "error_type": "response_lost",
        "status_code": None,
        "reason": "connection",
        "resumable": True,
    },
    "truncated_response": {
        "error_type": "truncated_response",
        "status_code": None,
        "reason": None,
        "resumable": True,
    },
}

INVALID_JSON_TEXT = "@@@ not valid json @@@"


def request_error(scenario: str, *, operation: str, provider: str) -> ProviderRequestError:
    """Build the classified provider error for one scripted scenario."""
    if scenario not in _REQUEST_ERROR_SPECS:
        raise ValueError(f"Scenario {scenario!r} does not raise ProviderRequestError")
    return ProviderRequestError(
        provider=provider, operation=operation, **_REQUEST_ERROR_SPECS[scenario]
    )


def _response_for(normal_response: Any, messages: Any, operation: str, json_mode: bool) -> str:
    if normal_response is None:
        return "[]" if json_mode else "synthetic response"
    if callable(normal_response):
        return normal_response(messages, operation, json_mode)
    return normal_response


class ScriptedFakeClient(FakeClient):
    """FakeClient with a per-call scenario script and structured attempt records."""

    def __init__(
        self,
        script: list[str] | tuple[str, ...] = (),
        *,
        default: str = "normal",
        normal_response: Any = None,
        delay_seconds: float = 0.05,
        provider: str = "fake",
        config=None,
    ) -> None:
        self.script = list(script)
        self.default_scenario = default
        self.normal_response = normal_response
        self.delay_seconds = delay_seconds
        self.provider_label = provider
        self.attempts: list[dict[str, Any]] = []
        self.sent_calls = 0
        self.received_responses = 0
        super().__init__(handler=self._handle, config=config)

    def _next(self) -> str:
        scenario = self.script.pop(0) if self.script else self.default_scenario
        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown scripted scenario: {scenario!r}")
        return scenario

    def _handle(self, messages: Any, operation: str, json_mode: bool) -> str:
        scenario = self._next()
        index = len(self.attempts)
        self.sent_calls += 1
        attempt: dict[str, Any] = {
            "call_index": index,
            "operation": operation,
            "json_mode": json_mode,
            "scenario": scenario,
            "request_sent": True,
            "messages": len(messages),
            "outcome": None,
        }
        self.attempts.append(attempt)
        try:
            if scenario == "normal":
                text = _response_for(self.normal_response, messages, operation, json_mode)
                attempt["outcome"] = "response"
                attempt["chars"] = len(text)
                self.received_responses += 1
                return text
            if scenario == "delay":
                time.sleep(self.delay_seconds)
                text = _response_for(self.normal_response, messages, operation, json_mode)
                attempt["outcome"] = "delayed_response"
                attempt["delay_seconds"] = self.delay_seconds
                attempt["chars"] = len(text)
                self.received_responses += 1
                return text
            if scenario == "empty_response":
                attempt["outcome"] = "empty_response"
                self.received_responses += 1
                return ""
            if scenario == "invalid_json":
                attempt["outcome"] = "invalid_json"
                self.received_responses += 1
                return INVALID_JSON_TEXT
            error = request_error(scenario, operation=operation, provider=self.provider_label)
            attempt["outcome"] = "error"
            attempt["status_code"] = error.status_code
            attempt["reason"] = error.reason
            attempt["resumable"] = error.resumable
            raise error
        except ProviderRequestError:
            raise

    def last_attempt(self) -> dict[str, Any] | None:
        return self.attempts[-1] if self.attempts else None


class ScriptedFakeProvider(FakeProvider):
    """FakeProvider adapter driving the real retry helper with scripted outcomes."""

    def __init__(
        self,
        cfg=None,
        *,
        script: list[str] | tuple[str, ...] = (),
        default: str = "normal",
        normal_response: Any = None,
        delay_seconds: float = 0.05,
    ) -> None:
        if cfg is None:
            from wenyi_core.llm.configuration import ProviderConfig

            cfg = ProviderConfig(kind="fake", max_retries=0)
        super().__init__(cfg)
        self.script = list(script)
        self.default_scenario = default
        self.normal_response = normal_response
        self.delay_seconds = delay_seconds
        self.attempts: list[dict[str, Any]] = []
        self.sent_calls = 0
        self.received_responses = 0

    def _next(self) -> str:
        scenario = self.script.pop(0) if self.script else self.default_scenario
        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown scripted scenario: {scenario!r}")
        return scenario

    def _request(self, messages, model, *, json_mode: bool, context: RequestContext) -> str:
        scenario = self._next()
        index = len(self.attempts)
        self.sent_calls += 1
        attempt: dict[str, Any] = {
            "attempt": index,
            "operation": context.operation,
            "profile": context.profile,
            "model": model.model,
            "json_mode": json_mode,
            "scenario": scenario,
            "request_sent": True,
            "outcome": None,
        }
        self.attempts.append(attempt)
        if scenario == "normal":
            text = _response_for(self.normal_response, messages, context.operation, json_mode)
            attempt["outcome"] = "response"
            attempt["chars"] = len(text)
            self.received_responses += 1
            return text
        if scenario == "delay":
            time.sleep(self.delay_seconds)
            text = _response_for(self.normal_response, messages, context.operation, json_mode)
            attempt["outcome"] = "delayed_response"
            attempt["delay_seconds"] = self.delay_seconds
            attempt["chars"] = len(text)
            self.received_responses += 1
            return text
        if scenario == "empty_response":
            attempt["outcome"] = "error"
            raise EmptyResponseError("scripted empty response")
        if scenario == "truncated_response":
            attempt["outcome"] = "error"
            raise TruncatedResponseError("scripted truncated response")
        if scenario == "invalid_json":
            attempt["outcome"] = "invalid_json"
            self.received_responses += 1
            return INVALID_JSON_TEXT
        error = request_error(scenario, operation=context.operation, provider=self.cfg.kind)
        attempt["outcome"] = "error"
        attempt["status_code"] = error.status_code
        attempt["reason"] = error.reason
        attempt["resumable"] = error.resumable
        raise error


def scripted_context(
    operation: str = "synthetic.operation",
    *,
    profile: str = "fake",
) -> tuple[RequestContext, dict[str, list[Any]]]:
    """Build a RequestContext and a log sink for direct FakeProvider tests."""
    log: dict[str, list[Any]] = {"events": [], "usage": [], "sleeps": []}

    @contextmanager
    def attempt_scope():
        yield

    context = RequestContext(
        operation=operation,
        profile=profile,
        max_tokens=None,
        emit=lambda event, **payload: log["events"].append({"event": event, **payload}),
        record_usage=lambda sample: log["usage"].append(sample),
        attempt_scope=attempt_scope,
        sleep=lambda seconds: log["sleeps"].append(seconds),
        redact_diagnostic=None,
        should_cancel=None,
    )
    return context, log


def run_provider_script(
    script: list[str] | tuple[str, ...],
    *,
    operation: str = "synthetic.operation",
    max_retries: int = 0,
    json_mode: bool = True,
    delay_seconds: float = 0.05,
) -> dict[str, Any]:
    """Run one ScriptedFakeProvider call and return outcome plus recorded attempts."""
    from wenyi_core.llm.configuration import ProviderConfig

    provider = ScriptedFakeProvider(
        ProviderConfig(kind="fake", max_retries=max_retries),
        script=script,
        delay_seconds=delay_seconds,
    )
    context, log = scripted_context(operation)
    result: dict[str, Any] = {
        "operation": operation,
        "max_retries": max_retries,
        "script": list(script),
        "attempts": provider.attempts,
        "sent_calls": 0,
        "received_responses": 0,
        "log": log,
        "status": None,
        "exception": None,
    }
    messages = [
        {"role": "system", "content": "synthetic system"},
        {"role": "user", "content": "synthetic user"},
    ]
    try:
        value = provider.generate(messages, preset_model(), json_mode=json_mode, context=context)
        result["status"] = "ok"
        result["value"] = value
    except BaseException as error:  # noqa: BLE001 - classification is the test subject
        result["status"] = "error"
        result["exception"] = type(error).__name__
        result["exception_message"] = str(error)
        result["exception_retryable"] = getattr(error, "retryable", None)
    result["sent_calls"] = provider.sent_calls
    result["received_responses"] = provider.received_responses
    result["attempts"] = provider.attempts
    return result
