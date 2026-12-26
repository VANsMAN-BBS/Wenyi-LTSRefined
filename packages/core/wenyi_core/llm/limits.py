"""Cooperative cancellation, invocation budgets and shared connection/account permits."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Condition, Event
from typing import TYPE_CHECKING

from .configuration import LLMConfig
from .policy import resolve_request_policy

if TYPE_CHECKING:
    from .scheduler import SharedRequestScheduler


class RequestStopped(BaseException):
    """Stop the workflow without converting a budget/cancellation into a model fallback."""


class RequestCancelled(RequestStopped):
    """Stop cooperatively at the caller's request, without reporting a failure."""


class LeaseLostError(RequestStopped):
    """Stop when a shared scheduler lease expired or was reclaimed by another holder."""


CANCEL_MESSAGE = "Model requests cancelled; completed work remains resumable"


@dataclass
class Reservation:
    started: float
    tokens: int
    actual_tokens: int | None = None
    lease_id: str | None = None


class RequestLimits:
    """Share limits across all operations of one invocation; never hold permits in backoff."""

    def __init__(
        self,
        config: LLMConfig,
        *,
        clock: Callable[[], float] = time.monotonic,
        scheduler: SharedRequestScheduler | None = None,
    ):
        self.config = config
        self.clock = clock
        self.scheduler = scheduler
        self.started = clock()
        self.cancelled = Event()
        self._condition = Condition()
        self._active: dict[str, int] = defaultdict(int)
        self._model_active: dict[tuple[str, str], int] = defaultdict(int)
        self._windows: dict[str, deque[Reservation]] = defaultdict(deque)
        self.requests = 0
        self.reserved_tokens = 0

    def cancel(self) -> None:
        self.cancelled.set()
        with self._condition:
            self._condition.notify_all()

    def _time_limit_error(self) -> RequestStopped | None:
        deadline = self.config.budget.deadline_seconds
        elapsed = self.clock() - self.started
        if deadline is not None and elapsed >= deadline:
            return RequestStopped("Model request deadline reached; resume with a new deadline")
        task_timeout = self.config.request_policy.timeouts.task_seconds
        if elapsed >= task_timeout:
            return RequestStopped("Task timeout reached; resume with a new task")
        return None

    def check(self) -> None:
        if self.cancelled.is_set():
            raise RequestCancelled(CANCEL_MESSAGE)
        error = self._time_limit_error()
        if error is not None:
            raise error

    def should_stop(self) -> bool:
        """Return True once cancellation or the task/deadline budget has elapsed."""
        return self.cancelled.is_set() or self._time_limit_error() is not None

    def stop_error(self) -> RequestStopped | None:
        """Return the precise cooperative stop error for an active request, if any."""
        if self.cancelled.is_set():
            return RequestCancelled(CANCEL_MESSAGE)
        return self._time_limit_error()

    def remaining_seconds(self) -> float | None:
        """Remaining task/deadline budget capped to the active request lifetime."""
        limits: list[float] = [self.config.request_policy.timeouts.task_seconds]
        deadline = self.config.budget.deadline_seconds
        if deadline is not None:
            limits.append(deadline)
        remaining = min(limits) - (self.clock() - self.started)
        return max(0.0, remaining)

    def wait_for_retry(self, delay: float) -> None:
        """Wait cooperatively without retaining a provider permit."""
        until = self.clock() + delay
        while True:
            self.check()
            remaining = until - self.clock()
            if remaining <= 0:
                return
            self.cancelled.wait(min(0.1, remaining))

    @contextmanager
    def attempt(
        self,
        connection: str,
        estimate: int,
        emit: Callable[..., None],
        *,
        model: str | None = None,
    ) -> Iterator[Reservation]:
        provider = self.config.providers[connection]
        policy = resolve_request_policy(self.config.request_policy, provider)
        provider_limit = policy.provider_requests
        model_limit = policy.model_requests
        quota = self.config.quotas.get(provider.quota_group or "")
        budget = self.config.budget
        if quota and quota.tokens_per_minute and estimate > quota.tokens_per_minute:
            emit(
                "llm_budget_exhausted",
                reason="tokens_per_minute",
                estimate=estimate,
                limit=quota.tokens_per_minute,
            )
            raise RequestStopped(
                "A request exceeds tokens_per_minute; reduce the batch/output limit"
            )
        last_reason = None
        while True:
            self.check()
            with self._condition:
                now = self.clock()
                window = self._windows[provider.quota_group or ""]
                while window and now - window[0].started >= 60:
                    window.popleft()
                reason = None
                stop_reason = None
                if budget.max_requests is not None and self.requests >= budget.max_requests:
                    # Completed attempts never release their request count; waiting cannot help.
                    stop_reason = "request_budget"
                elif (
                    budget.max_tokens is not None
                    and self.reserved_tokens + estimate > budget.max_tokens
                ):
                    if not any(self._active.values()):
                        stop_reason = "token_budget"
                    else:
                        reason = "token_budget"
                elif sum(self._active.values()) >= policy.project_requests:
                    reason = "project_concurrency"
                elif sum(self._active.values()) >= policy.global_requests:
                    reason = "global_concurrency"
                elif provider_limit is not None and self._active[connection] >= provider_limit:
                    reason = "connection_concurrency"
                elif (
                    model_limit is not None
                    and model is not None
                    and self._model_active[(connection, model)] >= model_limit
                ):
                    reason = "model_concurrency"
                elif (
                    quota
                    and quota.requests_per_minute is not None
                    and len(window) >= quota.requests_per_minute
                ):
                    reason = "requests_per_minute"
                elif (
                    quota
                    and quota.tokens_per_minute is not None
                    and sum(r.tokens for r in window) + estimate > quota.tokens_per_minute
                ):
                    reason = "tokens_per_minute"
                if stop_reason is None and reason is None:
                    reservation = Reservation(now, estimate)
                    self.requests += 1
                    self.reserved_tokens += estimate
                    self._active[connection] += 1
                    if model is not None:
                        self._model_active[(connection, model)] += 1
                    if quota:
                        window.append(reservation)
                    break
                if stop_reason is None:
                    changed_reason = reason != last_reason
                    if not changed_reason:
                        self._condition.wait(timeout=0.1)
            # Event sinks may take file locks; never call them while holding the permit lock.
            if stop_reason is not None:
                limit = (
                    budget.max_requests if stop_reason == "request_budget" else budget.max_tokens
                )
                emit(
                    "llm_budget_exhausted",
                    reason=stop_reason,
                    estimate=estimate,
                    limit=limit,
                    reserved_tokens=self.reserved_tokens,
                )
                raise RequestStopped(
                    "Model request budget exhausted"
                    if stop_reason == "request_budget"
                    else "Model token reservation budget exhausted"
                )
            if changed_reason:
                emit("llm_request_waiting", reason=reason)
                last_reason = reason
        failed = False
        sent = False
        shared_lease = None
        try:
            if self.scheduler is not None:
                shared_lease = self.scheduler.acquire_request(
                    connection,
                    model or "",
                    policy,
                    emit=emit,
                    should_cancel=self.cancelled.is_set,
                )
                if not self.scheduler.request_lease_valid(shared_lease):
                    raise LeaseLostError(
                        "Provider request lease was lost before sending; resume from saved progress"
                    )
                reservation.lease_id = shared_lease
            sent = True
            yield reservation
        except BaseException:
            failed = True
            raise
        else:
            stop = self.stop_error()
            if stop is not None:
                raise stop
            if (
                self.scheduler is not None
                and shared_lease is not None
                and not self.scheduler.request_lease_valid(shared_lease)
            ):
                raise LeaseLostError(
                    "Provider request lease was lost before completion; resume from saved progress"
                )
        finally:
            if shared_lease is not None and self.scheduler is not None:
                self.scheduler.release_request(shared_lease)
            with self._condition:
                if not sent:
                    # A cancelled/expired shared-slot wait never sent an HTTP request:
                    # return its request count, token reservation and quota slot.
                    self.requests = max(0, self.requests - 1)
                    self.reserved_tokens -= reservation.tokens
                    if quota:
                        for index, entry in enumerate(window):
                            if entry is reservation:
                                del window[index]
                                break
                elif reservation.actual_tokens is not None:
                    self.reserved_tokens += reservation.actual_tokens - reservation.tokens
                    reservation.tokens = reservation.actual_tokens
                elif failed:
                    # A failed attempt has no confirmed usage; release its reservation so
                    # failures alone cannot drive a false budget-exhausted stop.
                    self.reserved_tokens -= reservation.tokens
                self._active[connection] -= 1
                if model is not None:
                    self._model_active[(connection, model)] -= 1
                self._condition.notify_all()
