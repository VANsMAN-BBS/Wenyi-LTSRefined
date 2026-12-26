"""Bounded, credential-free request traces for provider diagnostics."""

from __future__ import annotations

import contextvars
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx2

from .policy import EffectiveRequestPolicy
from .usage import UsageSample

_CURRENT_TRACE: contextvars.ContextVar[RequestTrace | None] = contextvars.ContextVar(
    "wenyi_current_request_trace", default=None
)


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _elapsed_ms(start: float | None, end: float | None) -> float | None:
    if start is None or end is None:
        return None
    return round(max(0.0, end - start) * 1000, 2)


@dataclass
class RequestTrace:
    """One provider HTTP attempt; no request/response content or credentials are stored."""

    request_id: str
    attempt_id: str
    call_id: str
    operation: str
    profile: str
    connection: str
    provider: str
    model: str
    attempt_number: int
    streaming: bool
    policy: EffectiveRequestPolicy
    started_at: str = field(default_factory=_iso_now)
    started_monotonic: float = field(default_factory=time.monotonic)
    permit_monotonic: float | None = None
    connect_started_monotonic: float | None = None
    request_sent_monotonic: float | None = None
    headers_monotonic: float | None = None
    last_body_activity: float | None = None
    first_token_monotonic: float | None = None
    first_visible_monotonic: float | None = None
    finished_monotonic: float | None = None
    queue_wait_ms: float | None = None
    connect_ms: float | None = None
    first_byte_ms: float | None = None
    first_token_ms: float | None = None
    first_visible_token_ms: float | None = None
    output_duration_ms: float | None = None
    total_ms: float | None = None
    bytes_received: int = 0
    chunks_received: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    reasoning_tokens: int | None = None
    finish_reason: str | None = None
    http_status: int | None = None
    outcome: str = "running"
    error_class: str | None = None
    error_type: str | None = None
    error_category: str | None = None
    timeout_phase: str | None = None
    retryable: bool | None = None
    truncated: bool = False
    persisted: bool = False
    _connect_started: float | None = field(default=None, repr=False)
    _http_timeout_mutated: bool = field(default=False, repr=False)

    def mark_permit_acquired(self) -> None:
        self.permit_monotonic = time.monotonic()

    def request_anchor(self) -> float:
        """Start network deadlines after local client setup; fall back to permit time."""
        return (
            self.request_sent_monotonic
            or self.connect_started_monotonic
            or self.permit_monotonic
            or self.started_monotonic
        )

    def mark_queue_wait(self, waited: float) -> None:
        self.queue_wait_ms = round(max(0.0, waited) * 1000, 2)

    def http_event(self, request: httpx2.Request, name: str, info: dict[str, Any]) -> None:
        """Consume httpcore trace events without retaining request headers or bodies."""
        now = time.monotonic()
        if name == "connection.connect_tcp.started":
            self._connect_started = now
            self.connect_started_monotonic = now
        elif name == "connection.connect_tcp.complete":
            if self._connect_started is not None:
                self.connect_ms = _elapsed_ms(self._connect_started, now)
        elif name == "http11.send_request_headers.complete":
            self.request_sent_monotonic = now
        elif name == "http11.receive_response_headers.complete":
            self.headers_monotonic = now
            if self.request_sent_monotonic is not None:
                self.first_byte_ms = _elapsed_ms(self.request_sent_monotonic, now)
            result = info.get("return_value")
            if isinstance(result, tuple) and len(result) > 1 and isinstance(result[1], int):
                self.http_status = result[1]
            if not self._http_timeout_mutated:
                self._http_timeout_mutated = True
                anchor = (
                    self.request_sent_monotonic
                    or self.connect_started_monotonic
                    or self.permit_monotonic
                    or self.started_monotonic
                )
                elapsed = now - anchor
                remaining = max(0.001, self.policy.total_request_seconds - elapsed)
                extensions = request.extensions.get("timeout")
                if isinstance(extensions, dict):
                    extensions["read"] = remaining
        elif name in {
            "http11.receive_response_body.started",
            "http11.receive_response_body.complete",
        }:
            self.last_body_activity = now

    def mark_chunk(
        self,
        *,
        content_chars: int = 0,
        reasoning_chars: int = 0,
        has_visible: bool = False,
        has_reasoning: bool = False,
        finish_reason: str | None = None,
    ) -> None:
        now = time.monotonic()
        self.chunks_received += 1
        self.bytes_received += max(0, content_chars) + max(0, reasoning_chars)
        if finish_reason:
            self.finish_reason = finish_reason
        if has_reasoning or has_visible:
            if self.first_token_monotonic is None:
                self.first_token_monotonic = now
                anchor = (
                    self.request_sent_monotonic
                    or self.connect_started_monotonic
                    or self.permit_monotonic
                )
                if anchor is not None:
                    self.first_token_ms = _elapsed_ms(anchor, now)
            if has_visible and self.first_visible_monotonic is None:
                self.first_visible_monotonic = now
                anchor = (
                    self.request_sent_monotonic
                    or self.connect_started_monotonic
                    or self.permit_monotonic
                )
                if anchor is not None:
                    self.first_visible_token_ms = _elapsed_ms(anchor, now)
        if self.first_token_monotonic is not None:
            self.output_duration_ms = _elapsed_ms(self.first_token_monotonic, now)

    def mark_usage(
        self, sample: UsageSample | None, *, reasoning_tokens: int | None = None
    ) -> None:
        if sample is not None:
            self.input_tokens = sample.prompt_tokens
            self.output_tokens = sample.completion_tokens
            self.total_tokens = sample.total_tokens
        if reasoning_tokens is not None:
            self.reasoning_tokens = reasoning_tokens

    def finish(self, *, outcome: str, persisted: bool = False) -> None:
        now = time.monotonic()
        self.finished_monotonic = now
        self.outcome = outcome
        self.persisted = persisted
        self.total_ms = _elapsed_ms(self.started_monotonic, now)
        if self.headers_monotonic is not None and self.first_token_monotonic is None:
            # Waiting for the first body token after headers.
            pass
        if self.first_token_monotonic is not None and self.output_duration_ms is None:
            self.output_duration_ms = _elapsed_ms(self.first_token_monotonic, now)

    def log_fields(self) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "request_id": self.request_id,
            "attempt_id": self.attempt_id,
            "call_id": self.call_id,
            "operation": self.operation,
            "profile": self.profile,
            "connection": self.connection,
            "provider": self.provider,
            "model": self.model,
            "attempt_number": self.attempt_number,
            "retry_count": max(0, self.attempt_number - 1),
            "streaming": self.streaming,
            "started_at": self.started_at,
            "outcome": self.outcome,
            "bytes_received": self.bytes_received,
            "chunks_received": self.chunks_received,
            "finish_reason": self.finish_reason,
            "http_status": self.http_status,
            "queue_wait_ms": self.queue_wait_ms,
            "connect_ms": self.connect_ms,
            "first_byte_ms": self.first_byte_ms,
            "first_token_ms": self.first_token_ms,
            "first_visible_token_ms": self.first_visible_token_ms,
            "output_duration_ms": self.output_duration_ms,
            "total_ms": self.total_ms,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "error_class": self.error_class,
            "error_type": self.error_type,
            "error_category": self.error_category,
            "timeout_phase": self.timeout_phase,
            "retryable": self.retryable,
            "truncated": self.truncated,
            "persisted": self.persisted,
        }
        return {key: value for key, value in fields.items() if value is not None}


def current_trace() -> RequestTrace | None:
    return _CURRENT_TRACE.get()


def set_current_trace(trace: RequestTrace | None):
    return _CURRENT_TRACE.set(trace)


def reset_current_trace(token) -> None:
    _CURRENT_TRACE.reset(token)


class TracingHttpxClient(httpx2.Client):
    """httpx2 client that attaches per-attempt httpcore trace events."""

    def send(self, request: httpx2.Request, **kwargs: Any) -> httpx2.Response:
        trace = _CURRENT_TRACE.get()
        if trace is not None and "trace" not in request.extensions:
            request.extensions["trace"] = lambda name, info: trace.http_event(request, name, info)
        return super().send(request, **kwargs)
