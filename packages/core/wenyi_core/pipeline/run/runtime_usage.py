"""Run-owned usage checkpoint and recoverable book/Review ledger publication."""

from __future__ import annotations

from contextlib import AbstractContextManager
from threading import Lock
from typing import Any, Protocol
from uuid import uuid4
from weakref import WeakKeyDictionary

from wenyi_core.llm.usage import (
    empty_usage,
    merge_usage_summaries,
    usage_delta,
    validate_usage,
)


class UsageSource(Protocol):
    def usage_summary(self) -> dict[str, Any]: ...


class UsageLedger(Protocol):
    def load_usage(self) -> dict[str, Any] | None: ...
    def prepare_usage_commit(self, ledgers: dict[str, dict]) -> None: ...
    def recover_usage(self) -> None: ...
    def log_event(self, event: str, **payload: Any) -> None: ...
    def state_lock(self) -> AbstractContextManager[Any]: ...


class ReviewUsageLedger(Protocol):
    @property
    def review_id(self) -> str: ...
    def load_usage(self) -> dict[str, Any] | None: ...
    def save_usage(self, data: dict[str, Any], /) -> None: ...


_FALLBACK_SOURCE_IDS: dict[int, str] = {}
_FALLBACK_SOURCE_IDS_LOCK = Lock()


def _fallback_source_id(source: Any) -> str:
    """Give wrappers lacking a tracker a stable identity for this process."""
    try:
        return _SOURCE_IDS.setdefault(source, uuid4().hex)
    except (TypeError, AttributeError):
        key = id(source)
        with _FALLBACK_SOURCE_IDS_LOCK:
            return _FALLBACK_SOURCE_IDS.setdefault(key, uuid4().hex)


_SOURCE_IDS: WeakKeyDictionary[Any, str] = WeakKeyDictionary()


def _source_state(source: Any) -> tuple[str, dict[str, Any]]:
    """Return ``(source_identity, validated_summary)`` for a client, tracker or wrapper.

    Real LLM clients expose ``usage_snapshot``; test wrappers commonly expose the
    underlying ``UsageTracker`` as ``tracker`` or ``usage``.  Both resolve to the
    tracker's identity, so two coordinators sharing one tracker share the same
    persisted watermark even when each is handed a different wrapper object.
    """
    snapshot = getattr(source, "usage_snapshot", None)
    if callable(snapshot):
        identity, summary = snapshot()
        return str(identity), validate_usage(summary)
    tracker = getattr(source, "usage", None)
    if tracker is None:
        tracker = getattr(source, "tracker", None)
    if tracker is not None and callable(getattr(tracker, "summary", None)):
        identity = getattr(tracker, "identity", None)
        if not isinstance(identity, str) or not identity:
            identity = _fallback_source_id(tracker)
        return identity, validate_usage(tracker.summary())
    return _fallback_source_id(source), validate_usage(source.usage_summary())


def _increment_with_snapshot(
    increment: dict[str, Any], source_id: str, current: dict[str, Any]
) -> dict[str, Any]:
    """Attach the current cumulative source watermark to one usage increment."""
    snapshot = validate_usage(current)
    snapshot.pop("source_snapshots", None)
    payload = dict(increment)
    payload["source_snapshots"] = {source_id: snapshot}
    return payload


class UsageCoordinator:
    """Own one usage publication path with persisted per-source watermarks.

    A provider call is identified by ``(source_identity, cumulative call position)``.
    The ledger keeps a cumulative snapshot for every accounting source.  A flush
    computes the delta from the persisted snapshot (falling back to this
    coordinator's start checkpoint for an unseen source), then prepares a journal
    holding complete ledger snapshots.  Because the watermark travels inside the
    journaled ledger, retries, repeated flushes, shared trackers, multiple
    coordinators and recovery after a crash between prepare and publication all
    observe the already-applied snapshot and cannot count the same call twice.

    Read-merge-prepare and publication use separate state transactions: rolling back
    publication must not erase the journal that justified advancing the source.
    Each prepare first recovers any earlier journal, including another coordinator's.
    """

    def __init__(self, source: UsageSource):
        self._source = source
        self._checkpoint = validate_usage(source.usage_summary())
        self._lock = Lock()

    def flush(
        self,
        store: UsageLedger,
        *,
        scope: str,
        review: ReviewUsageLedger | None = None,
    ) -> dict[str, Any]:
        # Keep this coordinator's prepare/publish serialized across both transactions.
        with self._lock:
            with store.state_lock():
                store.recover_usage()
                source_id, current = _source_state(self._source)
                accumulated = validate_usage(store.load_usage() or empty_usage())
                applied = accumulated.get("source_snapshots", {}).get(source_id)
                baseline = applied if applied is not None else self._checkpoint
                increment = usage_delta(current, baseline)
                if not increment["totals"]["calls"]:
                    if review is not None and review.load_usage() is None:
                        review.save_usage(empty_usage())
                    return accumulated
                increment_with_snapshot = _increment_with_snapshot(increment, source_id, current)
                cumulative = merge_usage_summaries(accumulated, increment_with_snapshot)
                ledgers = {"usage.json": cumulative}
                if review is not None:
                    review_cumulative = merge_usage_summaries(
                        review.load_usage() or empty_usage(), increment_with_snapshot
                    )
                    ledgers[f"reviews/{review.review_id}/usage.json"] = review_cumulative
                store.prepare_usage_commit(ledgers)
            # Exiting the state lock commits SQL journals; file journals are already durable.
            self._checkpoint = current
            with store.state_lock():
                store.recover_usage()
                store.log_event(
                    "usage_summary",
                    scope=scope,
                    increment=increment,
                    cumulative=cumulative,
                )
            return cumulative
