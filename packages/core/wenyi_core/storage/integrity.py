"""Process-scoped cache of successful SQLite integrity checks.

The default ``SqliteStorage`` keeps the conservative behaviour of checking every new
connection.  A long-lived host such as the Desktop sidecar can inject a guard so the
expensive full-database ``PRAGMA quick_check`` runs once per database path per
process; later connections still validate schema version, journal mode and pragmas,
and corruption discovered by SQLite during normal access still propagates.

Failures are never cached.  A host invalidates a path after deleting, restoring or
otherwise replacing a database file so a reused path is checked again.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable


class DatabaseIntegrityGuard:
    """Run one successful full integrity check per database path in this process."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._verified: set[str] = set()
        self._path_locks: dict[str, threading.Lock] = {}

    @staticmethod
    def _key(database_path: str) -> str:
        return os.path.normcase(os.path.abspath(database_path))

    def ensure_verified(self, database_path: str, check: Callable[[], None]) -> None:
        """Call ``check`` unless this path already passed in this process.

        A per-path lock prevents two first connections from running the full scan at
        the same time; different project databases may still be checked independently.
        """
        key = self._key(database_path)
        with self._lock:
            path_lock = self._path_locks.setdefault(key, threading.Lock())
        with path_lock:
            with self._lock:
                if key in self._verified:
                    return
            check()
            with self._lock:
                self._verified.add(key)

    def invalidate(self, database_path: str | None = None) -> None:
        """Forget one path (or every path) so its next connection is checked again."""
        with self._lock:
            if database_path is None:
                self._verified.clear()
            else:
                self._verified.discard(self._key(database_path))

    def is_verified(self, database_path: str) -> bool:
        """Whether this process has a successful check recorded for the path."""
        with self._lock:
            return self._key(database_path) in self._verified


__all__ = ["DatabaseIntegrityGuard"]
