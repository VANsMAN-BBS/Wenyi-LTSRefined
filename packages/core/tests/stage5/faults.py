"""Test-only fault injection at Stage 5 lifecycle points.

Fault injection is off by default: constructing an injector without ``enabled=True``
or enabling it outside a pytest process raises or does nothing. Tests enable an
isolated injector instance explicitly and install wrappers with :func:`intercept` or
use :meth:`FaultInjector.guard`; no production module reads this file or its state.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

PROVIDER_BEFORE = "provider.before"
PROVIDER_AFTER = "provider.after"
RESULT_PARSE = "result.parse"
SAVE_BEFORE = "save.before"
SAVE_AFTER = "save.after"
COMMIT_BEFORE = "commit.before"
COMMIT_AFTER = "commit.after"
EXPORT_RENDER = "export.render"
EXPORT_PUBLISH = "export.publish"
LOCK_ENTER = "lock.enter"
LOCK_EXIT = "lock.exit"

LIFECYCLE_POINTS: dict[str, str] = {
    PROVIDER_BEFORE: "Before a provider/LLM call is dispatched",
    PROVIDER_AFTER: "After a provider call returned, before its result is parsed or saved",
    RESULT_PARSE: "While parsing/normalizing a model result",
    SAVE_BEFORE: "Before writing chapter, manifest, usage or artifact state",
    SAVE_AFTER: "After state was written but before the caller sees success",
    COMMIT_BEFORE: "Before a journal/commit boundary prepares or publishes a ledger",
    COMMIT_AFTER: "After a commit published state; a raised fault simulates a lost acknowledgement",
    EXPORT_RENDER: "During export rendering/format generation",
    EXPORT_PUBLISH: "Before/after publishing an export file to its final target",
    LOCK_ENTER: "Before entering a run/state/assemble lock context",
    LOCK_EXIT: "After leaving a lock context",
}

# Which Stage 4 reliability risks this framework can exercise without product changes.
STAGE4_RISK_POINTS: dict[str, tuple[str, ...]] = {
    "R-01": (PROVIDER_BEFORE, PROVIDER_AFTER, RESULT_PARSE),
    "R-02": (COMMIT_BEFORE, COMMIT_AFTER, PROVIDER_AFTER),
    "R-03": (SAVE_BEFORE, SAVE_AFTER, LOCK_ENTER, LOCK_EXIT),
    "R-04": (PROVIDER_BEFORE, PROVIDER_AFTER, LOCK_EXIT),
    "R-05": (EXPORT_RENDER, EXPORT_PUBLISH),
    "R-06": (LOCK_ENTER, LOCK_EXIT, PROVIDER_BEFORE),
    "R-07": (RESULT_PARSE, SAVE_BEFORE),
    "R-11": (LOCK_ENTER, LOCK_EXIT, COMMIT_BEFORE),
    "R-12": (EXPORT_RENDER, RESULT_PARSE),
    "R-13": (COMMIT_BEFORE, COMMIT_AFTER, SAVE_AFTER),
    "R-16": (PROVIDER_BEFORE, PROVIDER_AFTER),
    "R-17": (SAVE_BEFORE, SAVE_AFTER, COMMIT_BEFORE),
    "R-18": (PROVIDER_AFTER, RESULT_PARSE),
}


def _test_process_guard() -> None:
    if not os.environ.get("PYTEST_CURRENT_TEST"):
        raise RuntimeError("Stage 5 fault injection is only available inside pytest tests")


def _build_exception(factory: Any) -> BaseException:
    if isinstance(factory, BaseException):
        return factory
    if isinstance(factory, type) and issubclass(factory, BaseException):
        return factory()
    if callable(factory):
        produced = factory()
        if isinstance(produced, BaseException):
            return produced
    raise TypeError("Fault rule exception must be an exception, exception class or factory")


@dataclass
class FaultRule:
    """One trigger rule for a lifecycle point."""

    point: str
    action: str = "raise"
    exception: Any = OSError
    at_call: int = 1
    times: int = 1
    label: str = ""

    def __post_init__(self) -> None:
        if self.point not in LIFECYCLE_POINTS:
            raise ValueError(f"Unknown lifecycle point: {self.point!r}")
        if self.action not in {"raise", "callback"}:
            raise ValueError(f"Unsupported fault action: {self.action!r}")
        if self.at_call < 1 or self.times < 1:
            raise ValueError("at_call and times must be positive")


@dataclass
class FaultInjector:
    """Isolated fault controller; disabled unless a test enables it."""

    enabled: bool = False
    rules: dict[str, list[FaultRule]] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.enabled:
            _test_process_guard()

    def enable(self) -> FaultInjector:
        _test_process_guard()
        self.enabled = True
        return self

    def disable(self) -> None:
        self.enabled = False

    def __enter__(self) -> FaultInjector:
        self.enable()
        return self

    def __exit__(self, *_: Any) -> None:
        self.disable()

    def add(
        self,
        point: str,
        *,
        action: str = "raise",
        exception: Any = OSError,
        at_call: int = 1,
        times: int = 1,
        label: str = "",
    ) -> FaultInjector:
        self.rules.setdefault(point, []).append(
            FaultRule(
                point=point,
                action=action,
                exception=exception,
                at_call=at_call,
                times=times,
                label=label,
            )
        )
        return self

    def reset(self) -> None:
        self.rules.clear()
        self.counts.clear()
        self.events.clear()

    def trigger(self, point: str, **payload: Any) -> Any:
        """Record one trigger and fire any matching rule; no-op while disabled."""
        if point not in LIFECYCLE_POINTS:
            raise ValueError(f"Unknown lifecycle point: {point!r}")
        if not self.enabled:
            return None
        call = self.counts.get(point, 0) + 1
        self.counts[point] = call
        event: dict[str, Any] = {
            "seq": len(self.events),
            "point": point,
            "call": call,
            "payload": payload,
            "fired": False,
        }
        self.events.append(event)
        result: Any = None
        for rule in self.rules.get(point, []):
            if call != rule.at_call or rule.times <= 0:
                continue
            rule.times -= 1
            event["fired"] = True
            event["label"] = rule.label
            event["action"] = rule.action
            if rule.action == "callback":
                result = rule.exception(payload) if callable(rule.exception) else rule.exception
                continue
            error = _build_exception(rule.exception)
            raise error
        return result

    def fired(self, point: str | None = None) -> list[dict[str, Any]]:
        return [
            event
            for event in self.events
            if event.get("fired") and (point is None or event["point"] == point)
        ]

    def points(self) -> list[str]:
        return [event["point"] for event in self.events]

    @contextmanager
    def guard(self, enter: str, exit: str | None = None, **payload: Any) -> Iterator[None]:
        """Trigger on entry and optionally after the guarded body completes."""
        self.trigger(enter, **payload)
        yield
        if exit is not None:
            self.trigger(exit, **payload)


# Module-level default stays disabled; production code never imports it.
DEFAULT = FaultInjector()


def intercept(
    monkeypatch: Any,
    injector: FaultInjector,
    target: Any,
    name: str,
    *,
    before: str | None = None,
    after: str | None = None,
    payload_factory: Callable[..., dict[str, Any]] | None = None,
):
    """Wrap ``target.name`` with lifecycle triggers via ``monkeypatch.setattr``."""
    original = getattr(target, name)

    @functools.wraps(original)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if payload_factory is not None:
            payload = payload_factory(*args, **kwargs)
        else:
            payload = {"target": type(target).__name__, "method": name}
        if before is not None:
            injector.trigger(before, **payload)
        result = original(*args, **kwargs)
        if after is not None:
            injector.trigger(after, **payload)
        return result

    monkeypatch.setattr(target, name, wrapper)
    return wrapper
