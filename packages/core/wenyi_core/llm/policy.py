"""Global request policy and provider override resolution for model calls."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

if TYPE_CHECKING:
    from .configuration import LLMConfig, ProviderConfig


class StreamingPolicyConfig(BaseModel):
    """Optional streaming behavior shared by every connection unless overridden."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    enabled: bool = False
    fallback_to_non_stream: bool = True


class TimeoutPolicyConfig(BaseModel):
    """Independent transport, model-generation and task time limits in seconds."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    connect_seconds: float = Field(default=20.0, gt=0, le=600, allow_inf_nan=False)
    first_byte_seconds: float = Field(default=600.0, gt=0, le=3600, allow_inf_nan=False)
    first_token_seconds: float = Field(default=300.0, gt=0, le=3600, allow_inf_nan=False)
    stream_idle_seconds: float = Field(default=180.0, gt=0, le=1800, allow_inf_nan=False)
    total_request_seconds: float = Field(default=600.0, gt=0, le=7200, allow_inf_nan=False)
    task_seconds: float = Field(default=3600.0, gt=0, le=86400, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_order(self) -> TimeoutPolicyConfig:
        total = self.total_request_seconds
        for name in (
            "connect_seconds",
            "first_byte_seconds",
            "first_token_seconds",
            "stream_idle_seconds",
        ):
            if getattr(self, name) > total:
                raise ValueError(
                    f"llm.request_policy.timeouts.{name} cannot exceed total_request_seconds"
                )
        if self.task_seconds < total:
            raise ValueError(
                "llm.request_policy.timeouts.task_seconds cannot be shorter than total_request_seconds"
            )
        return self


class ConcurrencyPolicyConfig(BaseModel):
    """Task concurrency and request concurrency limits, separately configurable."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    translation_tasks: int = Field(default=4, ge=1, le=16)
    review_tasks: int = Field(default=2, ge=1, le=16)
    autofix_tasks: int = Field(default=1, ge=1, le=16)
    project_requests: int = Field(default=4, ge=1, le=64)
    global_requests: int = Field(default=8, ge=1, le=128)
    provider_requests: int = Field(default=4, ge=1, le=64)
    model_requests: int | None = Field(default=None, ge=1, le=64)


class RetryPolicyConfig(BaseModel):
    """Bounded retry policy with exponential backoff, jitter and error-type gates."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    max_retries: int = Field(default=4, ge=0, le=10)
    backoff_enabled: bool = True
    initial_backoff_seconds: float = Field(default=1.0, ge=0, le=60, allow_inf_nan=False)
    backoff_multiplier: float = Field(default=2.0, ge=1, le=10, allow_inf_nan=False)
    max_backoff_seconds: float = Field(default=30.0, ge=0, le=300, allow_inf_nan=False)
    jitter: bool = True
    respect_retry_after: bool = True
    retry_connection_errors: bool = True
    retry_timeout_errors: bool = True
    retry_rate_limits: bool = True
    retry_server_errors: bool = True
    retry_empty_responses: bool = True


class RequestPolicyConfig(BaseModel):
    """Global policy stored once in Settings; frozen into each job snapshot."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    streaming: StreamingPolicyConfig = Field(default_factory=StreamingPolicyConfig)
    timeouts: TimeoutPolicyConfig = Field(default_factory=TimeoutPolicyConfig)
    concurrency: ConcurrencyPolicyConfig = Field(default_factory=ConcurrencyPolicyConfig)
    retry: RetryPolicyConfig = Field(default_factory=RetryPolicyConfig)


class StreamingOverride(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    enabled: bool | None = None
    fallback_to_non_stream: bool | None = None


class TimeoutOverride(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    connect_seconds: float | None = Field(default=None, gt=0, le=600, allow_inf_nan=False)
    first_byte_seconds: float | None = Field(default=None, gt=0, le=3600, allow_inf_nan=False)
    first_token_seconds: float | None = Field(default=None, gt=0, le=3600, allow_inf_nan=False)
    stream_idle_seconds: float | None = Field(default=None, gt=0, le=1800, allow_inf_nan=False)
    total_request_seconds: float | None = Field(default=None, gt=0, le=7200, allow_inf_nan=False)


class ConcurrencyOverride(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    provider_requests: int | None = Field(default=None, ge=1, le=64)
    model_requests: int | None = Field(default=None, ge=1, le=64)


class RetryOverride(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    max_retries: int | None = Field(default=None, ge=0, le=10)
    backoff_enabled: bool | None = None
    initial_backoff_seconds: float | None = Field(default=None, ge=0, le=60, allow_inf_nan=False)
    backoff_multiplier: float | None = Field(default=None, ge=1, le=10, allow_inf_nan=False)
    max_backoff_seconds: float | None = Field(default=None, ge=0, le=300, allow_inf_nan=False)
    jitter: bool | None = None
    respect_retry_after: bool | None = None
    retry_connection_errors: bool | None = None
    retry_timeout_errors: bool | None = None
    retry_rate_limits: bool | None = None
    retry_server_errors: bool | None = None
    retry_empty_responses: bool | None = None


class ProviderPolicyOverrideConfig(BaseModel):
    """Optional advanced per-connection overrides layered over the global policy."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    streaming: StreamingOverride = Field(default_factory=StreamingOverride)
    timeouts: TimeoutOverride = Field(default_factory=TimeoutOverride)
    concurrency: ConcurrencyOverride = Field(default_factory=ConcurrencyOverride)
    retry: RetryOverride = Field(default_factory=RetryOverride)


@dataclass(frozen=True)
class EffectiveRequestPolicy:
    """Concrete policy resolved for one connection inside a frozen job configuration."""

    stream: bool
    fallback_to_non_stream: bool
    connect_seconds: float
    first_byte_seconds: float
    first_token_seconds: float
    stream_idle_seconds: float
    total_request_seconds: float
    task_seconds: float
    translation_tasks: int
    review_tasks: int
    autofix_tasks: int
    project_requests: int
    global_requests: int
    provider_requests: int
    model_requests: int | None
    retry: RetryPolicyConfig
    stream_source: Literal["global", "provider"] = "global"


def _pick(value: Any, fallback: Any) -> Any:
    return fallback if value is None else value


def resolve_request_policy(
    policy: RequestPolicyConfig, connection: ProviderConfig | None = None
) -> EffectiveRequestPolicy:
    """Merge global policy -> provider override -> concrete immutable snapshot."""
    override = connection.policy if connection is not None else None
    if override is None:
        override = ProviderPolicyOverrideConfig()
    timeouts = policy.timeouts
    concurrency = policy.concurrency
    retry = policy.retry
    stream = policy.streaming.enabled
    stream_source: Literal["global", "provider"] = "global"
    if connection is not None and connection.stream is not None:
        stream = connection.stream
        stream_source = "provider"
    if override.streaming.enabled is not None:
        stream = override.streaming.enabled
        stream_source = "provider"
    flat_provider = connection
    provider_requests = concurrency.provider_requests
    if flat_provider is not None and flat_provider.max_concurrency is not None:
        provider_requests = flat_provider.max_concurrency
    if override.concurrency.provider_requests is not None:
        provider_requests = override.concurrency.provider_requests
    model_requests = (
        override.concurrency.model_requests
        if override.concurrency.model_requests is not None
        else concurrency.model_requests
    )
    total_request = _pick(override.timeouts.total_request_seconds, timeouts.total_request_seconds)
    if override.timeouts.total_request_seconds is None and flat_provider is not None:
        total_request = _pick(flat_provider.timeout, timeouts.total_request_seconds)
    retry_data = retry.model_dump()
    for key in retry_data:
        value = getattr(override.retry, key)
        if value is not None:
            retry_data[key] = value
    if override.retry.max_retries is None and flat_provider is not None:
        if flat_provider.max_retries is not None:
            retry_data["max_retries"] = flat_provider.max_retries
    effective_retry = RetryPolicyConfig.model_validate(retry_data)
    first_byte = _pick(override.timeouts.first_byte_seconds, timeouts.first_byte_seconds)
    first_token = _pick(override.timeouts.first_token_seconds, timeouts.first_token_seconds)
    stream_idle = _pick(override.timeouts.stream_idle_seconds, timeouts.stream_idle_seconds)
    connect = _pick(override.timeouts.connect_seconds, timeouts.connect_seconds)
    # Provider total timeout is a hard ceiling: layered timeouts cannot exceed it.
    first_byte = min(first_byte, total_request)
    first_token = min(first_token, total_request)
    stream_idle = min(stream_idle, total_request)
    connect = min(connect, total_request)
    return EffectiveRequestPolicy(
        stream=stream,
        fallback_to_non_stream=_pick(
            override.streaming.fallback_to_non_stream, policy.streaming.fallback_to_non_stream
        ),
        connect_seconds=connect,
        first_byte_seconds=first_byte,
        first_token_seconds=first_token,
        stream_idle_seconds=stream_idle,
        total_request_seconds=total_request,
        task_seconds=timeouts.task_seconds,
        translation_tasks=concurrency.translation_tasks,
        review_tasks=concurrency.review_tasks,
        autofix_tasks=concurrency.autofix_tasks,
        project_requests=concurrency.project_requests,
        global_requests=concurrency.global_requests,
        provider_requests=provider_requests,
        model_requests=model_requests,
        retry=effective_retry,
        stream_source=stream_source,
    )


def policy_for(llm: LLMConfig, connection: str | None) -> EffectiveRequestPolicy:
    provider = llm.providers.get(connection) if connection else None
    return resolve_request_policy(llm.request_policy, provider)
