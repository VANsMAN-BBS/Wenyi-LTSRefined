"""Safe, provider-independent diagnostics for failed model requests."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .json_parser import JsonParseError
from .retrying import (
    EmptyResponseError,
    InterruptedStreamError,
    ProviderProtocolError,
    ProviderRequestError,
    ProviderTimeoutError,
    TruncatedResponseError,
    error_status_code,
    retry_reason,
)

# Stable error classes for retry policy, request traces and diagnostics.
ERROR_CLASSES = frozenset(
    {
        "authentication",
        "rate_limit",
        "server",
        "connection",
        "timeout",
        "protocol",
        "empty_response",
        "truncated_response",
        "context_limit",
        "content_validation",
        "invalid_request",
        "billing",
        "unknown",
    }
)


@dataclass(frozen=True)
class ProviderFailure:
    """A diagnostic that never includes provider response or request contents."""

    status_code: int | None
    category: str
    message: str
    error_class: str = "unknown"
    timeout_phase: str | None = None
    wait_seconds: float | None = None

    def log_fields(self) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "error_category": self.category,
            "error_class": self.error_class,
            "error_message": self.message,
        }
        if self.status_code is not None:
            fields["status_code"] = self.status_code
        if self.timeout_phase is not None:
            fields["timeout_phase"] = self.timeout_phase
        if self.wait_seconds is not None:
            fields["retry_after_seconds"] = self.wait_seconds
        return fields


_HTTP_FAILURES = {
    400: (
        "invalid_request",
        "invalid_request",
        "The provider rejected the request. Check the model configuration.",
    ),
    401: (
        "authentication_failed",
        "authentication",
        "Provider authentication failed. Check the API key.",
    ),
    402: (
        "insufficient_balance",
        "billing",
        "The provider reported insufficient balance. Recharge the account or change provider.",
    ),
    403: (
        "permission_denied",
        "authentication",
        "Provider access was denied. Check account and model permissions.",
    ),
    404: (
        "model_or_endpoint_not_found",
        "invalid_request",
        "The provider model or endpoint was not found. Check the model and endpoint configuration.",
    ),
    408: ("timeout", "timeout", "The provider request timed out. Try again later."),
    413: ("context_limit", "context_limit", "The request exceeds the provider context limit."),
    422: (
        "invalid_request",
        "invalid_request",
        "The provider rejected the request. Check the model configuration.",
    ),
    429: ("rate_limited", "rate_limit", "The provider rate limit was reached. Try again later."),
}
_RESPONSE_FAILURES = (
    (
        TruncatedResponseError,
        "truncated_response",
        "truncated_response",
        "The provider response was truncated.",
    ),
    (
        EmptyResponseError,
        "empty_response",
        "empty_response",
        "The provider returned no usable text.",
    ),
    (
        InterruptedStreamError,
        "connection_failed",
        "connection",
        "The provider ended the stream before the response was complete.",
    ),
    (
        ProviderProtocolError,
        "protocol_error",
        "protocol",
        "The provider response did not match the expected protocol.",
    ),
    (JsonParseError, "invalid_json", "protocol", "The provider response was not valid JSON."),
    (json.JSONDecodeError, "invalid_json", "protocol", "The provider response was not valid JSON."),
)


def _context_limit_code(error: Any) -> bool:
    """Detect well-known context-limit error codes without copying response text."""
    current: Any = error
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        body = getattr(current, "body", None)
        candidates: list[Any] = [body]
        response = getattr(current, "response", None)
        if response is not None:
            try:
                candidates.append(response.json())
            except Exception:
                pass
        for item in candidates:
            if isinstance(item, dict):
                detail = item.get("error", item)
                if isinstance(detail, dict):
                    code = detail.get("code") or detail.get("type")
                    if isinstance(code, str) and code.lower() in {
                        "context_length_exceeded",
                        "context_window_exceeded",
                        "max_tokens_exceeded",
                    }:
                        return True
        current = current.__cause__ or current.__context__
    return False


def _retry_after_seconds(error: Any) -> float | None:
    # Imported lazily to keep the error projection independent of retry orchestration.
    from .retrying import _retry_after_seconds as parse_retry_after

    return parse_retry_after(error)


def describe_provider_failure(error: BaseException) -> ProviderFailure:
    """Normalize known failures without inspecting or copying raw error messages."""
    if isinstance(error, ProviderRequestError):
        status = error.status_code
        if status is None or status not in _HTTP_FAILURES:
            timeout_phase = getattr(error, "timeout_phase", None)
            if error.reason == "timeout" or timeout_phase:
                return ProviderFailure(
                    status,
                    "timeout",
                    "The provider request timed out. Try again later.",
                    error_class="timeout",
                    timeout_phase=timeout_phase,
                )
    status = error_status_code(error)
    if status in _HTTP_FAILURES:
        category, error_class, message = _HTTP_FAILURES[status]
        if status in {400, 422} and _context_limit_code(error):
            category, error_class, message = (
                "context_limit",
                "context_limit",
                "The request exceeds the provider context limit.",
            )
        return ProviderFailure(
            status,
            category,
            message,
            error_class=error_class,
            wait_seconds=_retry_after_seconds(error) if status == 429 else None,
        )
    if status is not None:
        if status >= 500:
            return ProviderFailure(
                status,
                "provider_unavailable",
                "The provider is unavailable. Try again later.",
                error_class="server",
                wait_seconds=_retry_after_seconds(error) if status == 429 else None,
            )
        return ProviderFailure(
            status,
            "http_error",
            f"The provider returned HTTP {status}.",
            error_class="rate_limit" if status == 429 else "invalid_request",
        )

    current: BaseException | None = error
    seen: set[int] = set()
    names: list[str] = []
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        names.append(type(current).__name__)
        if isinstance(current, ProviderTimeoutError):
            return ProviderFailure(
                None,
                "timeout",
                f"The provider request timed out during {current.phase}.",
                error_class="timeout",
                timeout_phase=current.phase,
            )
        for error_type, category, error_class, message in _RESPONSE_FAILURES:
            if isinstance(current, error_type):
                return ProviderFailure(None, category, message, error_class=error_class)
        current = current.__cause__ or current.__context__

    reason = retry_reason(error)
    if reason == "timeout":
        return ProviderFailure(
            None,
            "timeout",
            "The provider request timed out. Try again later.",
            error_class="timeout",
        )
    if reason == "connection":
        return ProviderFailure(
            None,
            "connection_failed",
            "Could not connect to the provider. Check connectivity.",
            error_class="connection",
        )
    return ProviderFailure(
        None,
        "unknown_error",
        f"The provider request failed ({' caused by '.join(names)}).",
        error_class="unknown",
    )
