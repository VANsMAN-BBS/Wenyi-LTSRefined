"""Publish core progress callbacks through the injected telemetry cache port."""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone

from wenyi_core.events import ERROR_KIND, StructuredProgressFn, TranslationEvent, make_progress_fn

from .live_statistics import StatisticsCache

log = logging.getLogger(__name__)


class ProgressEmitter:
    """Publish progress to ``project:{id}`` through the injected telemetry cache."""

    def __init__(self, cache: StatisticsCache, project_id: str, run_id: str | None = None):
        self.run_id = run_id
        self._cache = cache
        self._project_id = project_id
        self.channel = f"project:{project_id}"
        self._started = time.monotonic()

    def emit(self, event: TranslationEvent) -> None:
        payload = {
            "run_id": self.run_id,
            "project_id": event.project_id or self._project_id,
            "kind": event.kind,
            "done": event.done,
            "total": event.total,
            "label": event.label,
            "payload": event.payload,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "elapsed_seconds": max(0.0, time.monotonic() - self._started),
        }
        try:
            encoded = json.dumps(payload, ensure_ascii=False)
            self._cache.set(f"{self.channel}:progress", encoded, ex=604800)
            self._cache.publish(self.channel, encoded)
        except Exception as exc:
            # Telemetry failures must not interrupt translation; persisted events remain available.
            log.warning(
                "Failed to publish progress for project %s: %s",
                self._project_id,
                exc,
                exc_info=False,
            )
            return None


def progress_fn(
    cache: StatisticsCache, project_id: str, *, kind: str = "progress", run_id: str | None = None
) -> StructuredProgressFn:
    """Build a core progress callback for the configured telemetry transport."""
    return make_progress_fn(ProgressEmitter(cache, project_id, run_id), project_id, kind=kind)


def publish_error(
    cache: StatisticsCache,
    project_id: str,
    *,
    code: str,
    message: str,
    run_id: str | None = None,
) -> None:
    """Broadcast a terminal failure so live clients stop waiting on a run.

    Publishing is best effort: a broken transport must never turn a task that
    already failed into a different failure, so every error is logged and
    swallowed, matching the progress path.
    """
    payload = {
        "kind": ERROR_KIND,
        "project_id": project_id,
        "run_id": run_id,
        "code": code,
        "message": message,
    }
    try:
        cache.publish(f"project:{project_id}", json.dumps(payload, ensure_ascii=False))
    except Exception as exc:
        log.warning("Failed to publish error for project %s: %s", project_id, exc, exc_info=False)
