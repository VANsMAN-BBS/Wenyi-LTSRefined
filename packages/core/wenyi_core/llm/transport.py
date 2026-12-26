"""Provider transport contracts without workflow orchestration or model selection."""

from __future__ import annotations

import os
import threading
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict

from .configuration import ProviderConfig, RequestPolicyConfig
from .limits import CANCEL_MESSAGE, RequestCancelled
from .policy import EffectiveRequestPolicy, resolve_request_policy
from .retrying import RetryReporter, provider_retry
from .thinking import ThinkingControl
from .tracing import RequestTrace
from .usage import UsageSample

OptionsT = TypeVar("OptionsT", bound=BaseModel)
Messages = list[dict[str, str]]


@dataclass(frozen=True)
class ResolvedModel(Generic[OptionsT]):
    model: str
    options: OptionsT


class ConnectionOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


@dataclass
class RequestContext:
    """Per-call hooks; shared adapters never retain mutable request context."""

    operation: str
    profile: str
    max_tokens: int | None
    emit: Callable[..., None]
    record_usage: Callable[[UsageSample | None], None]
    attempt_scope: Callable[..., Any]
    sleep: Callable[[float], None] | None = None
    redact_diagnostic: Callable[[str], str] | None = None
    should_cancel: Callable[[], bool] | None = None
    stop_error: Callable[[], BaseException | None] | None = None
    remaining_task_seconds: Callable[[], float | None] | None = None
    policy: EffectiveRequestPolicy | None = None
    request_id: str | None = None
    attempt_id: str | None = None
    trace: RequestTrace | None = None

    def effective_policy(self, cfg: ProviderConfig) -> EffectiveRequestPolicy:
        if self.policy is not None:
            return self.policy
        return resolve_request_policy(RequestPolicyConfig(), cfg)


def _cooperative_stop(context: RequestContext) -> BaseException:
    if context.stop_error is not None:
        error = context.stop_error()
        if error is not None:
            return error
    return RequestCancelled(CANCEL_MESSAGE)


def _request_stop(context: RequestContext) -> BaseException | None:
    if context.should_cancel is not None and context.should_cancel():
        return _cooperative_stop(context)
    if context.remaining_task_seconds is not None:
        remaining = context.remaining_task_seconds()
        if remaining is not None and remaining <= 0:
            return _cooperative_stop(context)
    return None


class ProviderAdapter(ABC):
    """Own an SDK connection; the shared retry helper wraps each guarded transport attempt."""

    default_base_url: str | None = None
    default_api_key_env: str | None = None
    requires_api_key = False
    requires_base_url = True
    supports_streaming = False
    protocol_version = 1
    connection_options: type[BaseModel] = ConnectionOptions
    thinking_control: ThinkingControl | None = None

    @classmethod
    def route_thinking(cls, connection: ProviderConfig, model: str) -> ThinkingControl | None:
        return cls.thinking_control

    def __init__(self, cfg: ProviderConfig, *, credentials: tuple[str | None] | None = None):
        self.validate_connection(cfg)
        self.cfg = cfg
        self.base_url = cfg.base_url or self.default_base_url
        self.api_key_env = cfg.api_key_env or self.default_api_key_env
        self._credentials = credentials
        self._client: Any = None
        self._client_lock = threading.Lock()

    @classmethod
    def validate_connection(cls, cfg: ProviderConfig) -> None:
        cls.connection_options.model_validate(cfg.model_extra or {})
        if cls.requires_base_url and not (cfg.base_url or cls.default_base_url):
            raise ValueError(f"Provider {cfg.kind} requires base_url")
        if cfg.stream is True and not cls.supports_streaming:
            raise ValueError(f"Provider {cfg.kind} does not support stream")
        if (
            cfg.policy is not None
            and cfg.policy.streaming.enabled is True
            and not cls.supports_streaming
        ):
            raise ValueError(f"Provider {cfg.kind} does not support stream")

    def validate_credentials(self) -> None:
        if self._credentials is not None:
            if not self.api_key() and (self.requires_api_key or self.api_key_env):
                raise RuntimeError(f"Provider {self.cfg.kind} has no configured credential")
            return
        if self.api_key_env:
            if not os.environ.get(self.api_key_env, "").strip():
                raise RuntimeError(
                    f"Environment variable {self.api_key_env} ({self.cfg.kind} API key) is not set"
                )
        elif self.requires_api_key:
            raise RuntimeError(f"Provider {self.cfg.kind} requires api_key_env")

    def api_key(self) -> str | None:
        """Read an injected snapshot, or retain the default environment behavior."""
        if self._credentials is not None:
            return self._credentials[0]
        return os.environ.get(self.api_key_env) if self.api_key_env else None

    def close(self) -> None:
        """Release pooled HTTP connections owned by this adapter."""
        with self._client_lock:
            client, self._client = self._client, None
        close = getattr(client, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass

    def __del__(self) -> None:
        try:
            self.close()
        except BaseException:
            pass

    def generate(
        self, messages: Messages, model: ResolvedModel, *, json_mode: bool, context: RequestContext
    ) -> str:
        def request() -> str:
            stop = _request_stop(context)
            if stop is not None:
                raise stop
            with context.attempt_scope():
                return self._request(messages, model, json_mode=json_mode, context=context)

        return self._generate_with_retry(request, context=context)

    def _generate_with_retry(self, request: Callable[[], str], *, context: RequestContext) -> str:
        """Keep one transient retry budget when an adapter negotiates a wire format."""
        policy = context.effective_policy(self.cfg)
        retry = policy.retry
        reporter = RetryReporter(
            provider=self.cfg.kind,
            profile=context.profile,
            stage=context.operation,
            max_attempts=retry.max_retries + 1,
            emit=context.emit,
            redact=context.redact_diagnostic,
        )

        return provider_retry(
            retry.max_retries,
            reporter,
            sleep=context.sleep,
            should_cancel=context.should_cancel,
            stop_error=context.stop_error,
            retry_policy=retry,
        )(request)()

    @abstractmethod
    def _request(
        self, messages: Messages, model: ResolvedModel, *, json_mode: bool, context: RequestContext
    ) -> str:
        raise NotImplementedError

    def list_models(self) -> list[str]:
        """Return model names the endpoint offers; adapters without a listing API return none."""
        raise NotImplementedError(f"Provider {self.cfg.kind} cannot list models")

    @classmethod
    def output_limit(cls, options: BaseModel, hint: int | None, explicit: int | None) -> int | None:
        return explicit if explicit is not None else hint
