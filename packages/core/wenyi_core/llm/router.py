"""Route registered operations through reusable adapters and one usage ledger."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterable, Mapping
from contextlib import contextmanager
from dataclasses import asdict, replace
from threading import Lock
from typing import Any
from uuid import uuid4

from .base import LLMClient, Messages
from .configuration import LLMConfig
from .credentials import CredentialRedactor, validate_credential
from .errors import describe_provider_failure
from .limits import LeaseLostError, RequestLimits
from .operations import require_operation
from .policy import resolve_request_policy
from .registry import provider_spec
from .retrying import is_retryable_provider_error, safe_provider_error
from .routing import ResolvedRoute, model_route, operation_route, resolve_routes
from .scheduler import SharedRequestScheduler
from .tracing import RequestTrace
from .transport import ProviderAdapter, RequestContext
from .usage import UsageSample


class RoutedLLMClient(LLMClient):
    """Freeze one routing plan per invocation; adapters never own cumulative usage."""

    def __init__(
        self,
        config: LLMConfig,
        *,
        credentials: Mapping[str, str | None] | None = None,
        adapters: Mapping[str, ProviderAdapter] | None = None,
        custom_steps_like: str | None = None,
        scheduler: SharedRequestScheduler | None = None,
    ) -> None:
        """Route registered operations; unregistered ones are errors unless
        ``custom_steps_like`` names the operation whose model serves a caller's own steps.
        ``adapters`` supplies connections that configuration alone cannot construct.
        """
        super().__init__()
        self._custom_steps_like = custom_steps_like
        self.config = LLMConfig.model_validate(config.model_dump())
        self._credentials = dict(credentials) if credentials is not None else None
        self._redact = None
        if self._credentials is not None:
            for secret in self._credentials.values():
                validate_credential(secret)
            self._redact = CredentialRedactor(self._credentials.values())
        self.routes = resolve_routes(self.config)
        self.scheduler = scheduler
        self.limits = RequestLimits(self.config, scheduler=scheduler)
        self._adapters: dict[str, ProviderAdapter] = dict(adapters or {})
        self._adapter_lock = Lock()
        if self.scheduler is not None:
            self.scheduler.add_lease_lost_listener(self._lease_lost)

    def _lease_lost(self, _lost: tuple[str, ...]) -> None:
        """Abort active requests promptly once this client's lease is no longer valid."""
        self.limits.cancel()
        with self._adapter_lock:
            adapters = list(self._adapters.values())
        for adapter in adapters:
            close = getattr(adapter, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass

    @contextmanager
    def task_scope(self, category: str):
        """Reserve one task-category slot shared across projects/processes."""
        if self.scheduler is None:
            yield
            return
        policy = resolve_request_policy(self.config.request_policy)
        limits = {
            "translation": policy.translation_tasks,
            "review": policy.review_tasks,
            "autofix": policy.autofix_tasks,
        }
        limit = limits.get(category, policy.translation_tasks)
        lease = self.scheduler.acquire_task(
            category,
            limit,
            emit=self._emit_event,
            should_cancel=self.limits.cancelled.is_set,
        )
        try:
            yield
        except BaseException:
            raise
        else:
            if not self.scheduler.task_lease_valid(lease):
                raise LeaseLostError(
                    "Task lease was lost before completion; resume from saved progress"
                )
        finally:
            self.scheduler.release_task(lease)

    def _log_event_sink_error(self, event: str) -> None:
        if self._redact is None:
            super()._log_event_sink_error(event)
        else:
            # The active exception context may still hold the raw provider failure.
            logging.getLogger(__name__).error("Failed to write LLM event: %s", event)

    def adapter(self, connection: str) -> ProviderAdapter:
        with self._adapter_lock:
            if connection not in self._adapters:
                cfg = self.config.providers[connection]
                adapter_type = provider_spec(cfg.kind).adapter_type()
                self._adapters[connection] = (
                    adapter_type(cfg)
                    if self._credentials is None
                    else adapter_type(cfg, credentials=(self._credentials.get(connection),))
                )
            return self._adapters[connection]

    def validate_credentials(self, operations: Iterable[str] | None = None) -> None:
        connections: set[str] = set()
        for operation in self.routes if operations is None else operations:
            require_operation(operation)
            route = self.routes[operation]
            connections.add(route.provider)
            self._validate_token_reservation(route)
            for profile in route.fallbacks:
                fallback = model_route(self.config, operation, profile, origin="fallback")
                connections.add(fallback.provider)
                self._validate_token_reservation(fallback)
        for connection in sorted(connections):
            self.adapter(connection).validate_credentials()

    def cancel(self) -> None:
        self.limits.cancel()

    def close(self) -> None:
        """Close pooled provider clients and release any held scheduler leases."""
        # Closing a client aborts in-flight work; a late response must not look successful.
        self.cancel()
        if self.scheduler is not None:
            self.scheduler.remove_lease_lost_listener(self._lease_lost)
        with self._adapter_lock:
            adapters = list(self._adapters.values())
            self._adapters.clear()
        for adapter in adapters:
            close = getattr(adapter, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
        if self.scheduler is not None:
            self.scheduler.close()

    def model_names(self) -> dict[str, str]:
        """Return the ``connection/model`` behind each identity in the usage summary."""
        operation = next(iter(self.routes))
        return {
            model_route(self.config, operation, name, origin="name").model_identity: name
            for name in self.config.models
        }

    def probe_profiles(
        self, profiles: Iterable[str] | None = None, *, timeout: float | None = None
    ) -> list:
        """Send live probes using this invocation's frozen configuration and credentials."""
        from .connectivity import DEFAULT_PROBE_TIMEOUT, probe_profiles

        return probe_profiles(
            self.config,
            profiles,
            credentials=self._credentials,
            timeout=DEFAULT_PROBE_TIMEOUT if timeout is None else timeout,
        )

    def request_snapshot(self, operation: str) -> dict[str, Any]:
        """Describe this client's effective routes without reading credentials or emitting events."""
        require_operation(operation)
        primary = self.routes[operation]
        routes = [
            primary,
            *(
                model_route(self.config, operation, profile, origin="explicit fallback")
                for profile in primary.fallbacks
            ),
        ]
        connections = {}
        protocols = {}
        for route in routes:
            connection = self.config.providers[route.provider]
            adapter = provider_spec(route.provider_kind).adapter_type()
            metadata = connection.model_dump(mode="json")
            metadata["base_url"] = route.endpoint
            metadata["api_key_env"] = connection.api_key_env or adapter.default_api_key_env
            connections[route.provider] = metadata
            protocols[route.provider] = adapter.protocol_version
        return {
            "operation": operation,
            "primary": primary.describe(),
            "fallbacks": [route.describe() for route in routes[1:]],
            "connections": connections,
            "adapter_protocols": protocols,
        }

    def complete(
        self,
        messages: Messages,
        *,
        operation: str,
        json_mode: bool = False,
        max_tokens: int | None = None,
    ) -> str:
        if self._custom_steps_like is not None and operation not in self.routes:
            # A caller's own label: same model, its own line in the usage report.
            route = (
                self.routes[self._custom_steps_like]
                if max_tokens is None
                else operation_route(self.config, self._custom_steps_like, output_hint=max_tokens)
            )
            primary = replace(route, operation=operation, origin="custom step", fallbacks=())
            return self._complete(messages, primary, json_mode=json_mode)
        require_operation(operation)
        primary = self.routes[operation]
        return self._complete(messages, primary, json_mode=json_mode, max_tokens=max_tokens)

    def _complete(
        self,
        messages: Messages,
        primary: ResolvedRoute,
        *,
        json_mode: bool,
        max_tokens: int | None = None,
    ) -> str:
        operation = primary.operation
        if max_tokens is not None:
            primary = operation_route(self.config, operation, output_hint=max_tokens)
        routes = [
            primary,
            *(
                model_route(
                    self.config,
                    operation,
                    profile,
                    origin="explicit fallback",
                    output_hint=max_tokens,
                )
                for profile in primary.fallbacks
            ),
        ]
        call_id = uuid4().hex
        attempt_number = 0
        for position, route in enumerate(routes):
            self.limits.check()
            policy = resolve_request_policy(
                self.config.request_policy, self.config.providers[route.provider]
            )
            metadata = {
                "call_id": call_id,
                "operation": operation,
                "stage": operation,
                "profile": route.profile,
                "connection": route.provider,
                "provider": route.provider_kind,
                "model": route.model,
                "inference_fingerprint": route.fingerprint,
                "max_output_tokens": route.max_output_tokens,
                "adapter_protocol": (
                    provider_spec(route.provider_kind).adapter_type().protocol_version
                ),
                **getattr(self, "_trace_context", {}),
            }

            def emit(event: str, **payload) -> None:
                data = {**metadata, "attempt": attempt_number, **payload}
                if self._redact is not None:
                    data = {
                        key: self._redact(value) if isinstance(value, str) else value
                        for key, value in data.items()
                    }
                self._emit_event(event, **data)

            emit("llm_request_scheduled")
            active_reservation = None
            active_trace: RequestTrace | None = None

            def record(sample: UsageSample | None) -> None:
                if sample is not None and active_reservation is not None:
                    active_reservation.actual_tokens = sample.total_tokens
                if active_trace is not None:
                    active_trace.mark_usage(sample)
                self.usage.record(
                    "direct",  # Schema v3 ledgers retain the historical attribution bucket.
                    sample,
                    operation,
                    provider=route.provider_identity,
                    model=route.model_identity,
                    labels={
                        route.provider_identity: f"{route.provider_kind} {route.endpoint or ''}".strip(),
                        route.model_identity: f"{route.provider_kind} / {route.model}",
                    },
                )
                if sample is not None:
                    emit("llm_usage", **asdict(sample))

            @contextmanager
            def attempt_scope():
                nonlocal active_reservation, active_trace, attempt_number
                self.limits.check()
                self._validate_token_reservation(route)
                payload = len(json.dumps(messages, ensure_ascii=False).encode("utf-8"))
                divisor = self.config.budget.token_estimate_divisor
                estimate = int(payload / divisor) + 256 + (route.max_output_tokens or 0)
                started_wait = time.monotonic()
                attempt_number += 1
                attempt_number_now = attempt_number
                request_id = f"{call_id}.{attempt_number_now}.{uuid4().hex[:8]}"
                attempt_id = uuid4().hex
                trace = RequestTrace(
                    request_id=request_id,
                    attempt_id=attempt_id,
                    call_id=call_id,
                    operation=operation,
                    profile=route.profile,
                    connection=route.provider,
                    provider=route.provider_kind,
                    model=route.model,
                    attempt_number=attempt_number_now,
                    streaming=policy.stream,
                    policy=policy,
                )
                attempt_error: BaseException | None = None
                context.policy = policy
                context.request_id = request_id
                context.attempt_id = attempt_id
                context.trace = trace
                with self.limits.attempt(
                    route.provider, estimate, emit, model=route.model
                ) as reservation:
                    trace.mark_permit_acquired()
                    trace.mark_queue_wait(time.monotonic() - started_wait)
                    active_reservation = reservation
                    active_trace = trace
                    emit(
                        "llm_request_started",
                        estimated_tokens=estimate,
                        request_id=request_id,
                        attempt_id=attempt_id,
                        streaming=policy.stream,
                        stream_source=policy.stream_source,
                    )
                    outcome = "error"
                    try:
                        yield
                        stop = self.limits.stop_error()
                        if stop is not None:
                            raise stop
                        if (
                            self.scheduler is not None
                            and reservation.lease_id is not None
                            and not self.scheduler.request_lease_valid(reservation.lease_id)
                        ):
                            raise LeaseLostError(
                                "Provider request lease was lost before completion; resume from saved progress"
                            )
                        outcome = "success"
                    except BaseException as error:
                        attempt_error = error
                        raise
                    finally:
                        active_reservation = None
                        active_trace = None
                        if attempt_error is not None:
                            failure = describe_provider_failure(attempt_error)
                            trace.error_class = failure.error_class
                            trace.error_category = failure.category
                            trace.error_type = type(attempt_error).__name__
                            trace.timeout_phase = failure.timeout_phase
                            trace.truncated = failure.error_class == "truncated_response"
                            trace.retryable = is_retryable_provider_error(
                                attempt_error, operation=operation, policy=policy.retry
                            )
                            trace.finish(outcome="error", persisted=False)
                        else:
                            trace.finish(outcome="success", persisted=outcome == "success")
                        emit("llm_request_trace", **trace.log_fields())

            context = RequestContext(
                operation=operation,
                profile=route.profile,
                max_tokens=route.max_output_tokens,
                emit=emit,
                record_usage=record,
                attempt_scope=attempt_scope,
                sleep=self.limits.wait_for_retry,
                redact_diagnostic=self._redact,
                should_cancel=self.limits.should_stop,
                stop_error=self.limits.stop_error,
                remaining_task_seconds=self.limits.remaining_seconds,
                policy=policy,
            )
            safe_error = None
            try:
                result = self.adapter(route.provider).generate(
                    [dict(message) for message in messages],
                    route.request_model(),
                    json_mode=json_mode,
                    context=context,
                )
            except Exception as error:
                stop = self.limits.stop_error()
                if stop is not None:
                    raise stop from None
                emit(
                    "llm_request_failed",
                    error_type=type(error).__name__,
                    **describe_provider_failure(error).log_fields(),
                )
                if position == len(routes) - 1 or not is_retryable_provider_error(
                    error, operation=operation, policy=policy.retry
                ):
                    if self._credentials is None:
                        raise
                    safe_error = safe_provider_error(
                        error, provider=route.provider_kind, operation=operation
                    )
                else:
                    emit("llm_model_failover", next_profile=routes[position + 1].profile)
            else:
                emit("llm_request_completed")
                return result
            # Raise outside the handler: do not retain even a suppressed SDK context.
            if safe_error is not None:
                raise safe_error from None
        raise RuntimeError("No model route was selected")

    def _validate_token_reservation(self, route: ResolvedRoute) -> None:
        connection = self.config.providers[route.provider]
        quota = self.config.quotas.get(connection.quota_group or "")
        if (
            self.config.budget.max_tokens or (quota and quota.tokens_per_minute)
        ) and route.max_output_tokens is None:
            raise ValueError(
                f"{route.operation}: token limits require an explicit max_output_tokens"
            )
