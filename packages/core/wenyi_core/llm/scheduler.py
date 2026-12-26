"""Cross-process provider request and task concurrency leases backed by SQLite."""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from .limits import CANCEL_MESSAGE, RequestCancelled
from .policy import EffectiveRequestPolicy

_LEASE_TABLES = frozenset({"request_leases", "task_leases"})

_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS request_leases (
        lease_id TEXT PRIMARY KEY,
        owner TEXT NOT NULL,
        pid INTEGER NOT NULL,
        provider TEXT NOT NULL,
        model TEXT NOT NULL,
        acquired_at REAL NOT NULL,
        expires_at REAL NOT NULL,
        fencing_token INTEGER NOT NULL DEFAULT 0
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_request_leases_owner ON request_leases(owner)",
    "CREATE INDEX IF NOT EXISTS idx_request_leases_expiry ON request_leases(expires_at)",
    "CREATE INDEX IF NOT EXISTS idx_request_leases_provider ON request_leases(provider, model)",
    """
    CREATE TABLE IF NOT EXISTS task_leases (
        lease_id TEXT PRIMARY KEY,
        owner TEXT NOT NULL,
        pid INTEGER NOT NULL,
        category TEXT NOT NULL,
        project_id TEXT NOT NULL,
        acquired_at REAL NOT NULL,
        expires_at REAL NOT NULL,
        fencing_token INTEGER NOT NULL DEFAULT 0
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_task_leases_owner ON task_leases(owner)",
    "CREATE INDEX IF NOT EXISTS idx_task_leases_expiry ON task_leases(expires_at)",
    "CREATE INDEX IF NOT EXISTS idx_task_leases_category ON task_leases(category)",
    """
    CREATE TABLE IF NOT EXISTS lease_counter (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        value INTEGER NOT NULL
    )
    """,
)


@dataclass(frozen=True)
class SchedulerStats:
    active_global: int
    active_provider: int
    active_model: int
    waiting_global: int
    waiting_provider: int


class SharedRequestScheduler:
    """Own short-lived SQLite leases; abandoned leases expire after ``ttl_seconds``.

    Every active lease is renewed by a per-process heartbeat. A crashed process stops renewing,
    so its leases expire and later acquisitions purge them instead of leaking permit slots.
    """

    def __init__(
        self,
        path: str | Path,
        *,
        ttl_seconds: float = 30.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.ttl_seconds = max(1.0, float(ttl_seconds))
        self.clock = clock
        self.owner = f"{os.getpid()}:{uuid4().hex}"
        self._lock = threading.Lock()
        self._request_ids: set[str] = set()
        self._task_ids: set[str] = set()
        self._lease_listeners: list[Callable[[tuple[str, ...]], None]] = []
        self._heartbeat_thread: threading.Thread | None = None
        self._closed = False
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        connection.execute("PRAGMA busy_timeout=5000")
        return connection

    def _initialize(self) -> None:
        for attempt in range(20):
            connection = self._connect()
            try:
                connection.execute("PRAGMA journal_mode=WAL")
                connection.execute("BEGIN IMMEDIATE")
                for statement in _SCHEMA:
                    connection.execute(statement)
                # Upgrade databases created by Stage 13 without requiring a reset.
                for table in _LEASE_TABLES:
                    columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
                    if "fencing_token" not in columns:
                        connection.execute(
                            f"ALTER TABLE {table} ADD COLUMN fencing_token INTEGER NOT NULL DEFAULT 0"
                        )
                maximum = max(
                    int(
                        connection.execute(
                            f"SELECT COALESCE(MAX(fencing_token), 0) FROM {table}"
                        ).fetchone()[0]
                    )
                    for table in _LEASE_TABLES
                )
                connection.execute(
                    "INSERT OR IGNORE INTO lease_counter (id, value) VALUES (1, ?)", (maximum,)
                )
                connection.execute(
                    "UPDATE lease_counter SET value = MAX(value, ?) WHERE id = 1", (maximum,)
                )
                connection.execute("COMMIT")
                return
            except sqlite3.OperationalError:
                try:
                    if connection.in_transaction:
                        connection.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                if attempt == 19:
                    raise
                time.sleep(0.05)
            finally:
                connection.close()

    def _write(self, function: Callable[[sqlite3.Connection], object]):
        for attempt in range(40):
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                result = function(connection)
                connection.execute("COMMIT")
                return result
            except sqlite3.OperationalError as error:
                connection.execute("ROLLBACK") if connection.in_transaction else None
                if "locked" not in str(error).lower() and "busy" not in str(error).lower():
                    raise
                if attempt == 39:
                    raise
                time.sleep(0.025)
            except BaseException:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise
            finally:
                connection.close()

    def _start_heartbeat(self) -> None:
        with self._lock:
            if self._closed:
                return
            if self._heartbeat_thread is not None and self._heartbeat_thread.is_alive():
                return
            thread = threading.Thread(
                target=self._heartbeat_loop, name="wenyi-provider-lease-heartbeat", daemon=True
            )
            self._heartbeat_thread = thread
            thread.start()

    def add_lease_lost_listener(self, listener: Callable[[tuple[str, ...]], None]) -> None:
        """Register a callback invoked when heartbeat or validation loses a lease."""
        with self._lock:
            if listener not in self._lease_listeners:
                self._lease_listeners.append(listener)

    def remove_lease_lost_listener(self, listener: Callable[[tuple[str, ...]], None]) -> None:
        with self._lock:
            if listener in self._lease_listeners:
                self._lease_listeners.remove(listener)

    def _notify_lease_lost(self, lost: tuple[str, ...]) -> None:
        if not lost:
            return
        with self._lock:
            listeners = tuple(self._lease_listeners)
        for listener in listeners:
            try:
                listener(lost)
            except Exception:
                pass

    @staticmethod
    def _next_fencing_token(connection: sqlite3.Connection) -> int:
        connection.execute("UPDATE lease_counter SET value = value + 1 WHERE id = 1")
        return int(connection.execute("SELECT value FROM lease_counter WHERE id = 1").fetchone()[0])

    def _renew_leases(self) -> tuple[str, ...]:
        """Renew unexpired leases once; expired/reclaimed leases become lost, never revived."""
        with self._lock:
            request_ids = tuple(self._request_ids)
            task_ids = tuple(self._task_ids)
        if not request_ids and not task_ids:
            return ()
        lost: list[str] = []

        def renew(connection: sqlite3.Connection) -> None:
            now = self.clock()
            expiry = now + self.ttl_seconds
            for lease_id in request_ids:
                cursor = connection.execute(
                    "UPDATE request_leases SET expires_at=? "
                    "WHERE lease_id=? AND owner=? AND expires_at > ?",
                    (expiry, lease_id, self.owner, now),
                )
                if cursor.rowcount == 0:
                    lost.append(lease_id)
            for lease_id in task_ids:
                cursor = connection.execute(
                    "UPDATE task_leases SET expires_at=? "
                    "WHERE lease_id=? AND owner=? AND expires_at > ?",
                    (expiry, lease_id, self.owner, now),
                )
                if cursor.rowcount == 0:
                    lost.append(lease_id)

        try:
            self._write(renew)
        except Exception:
            # A transient database failure is retried by a later heartbeat. If the
            # lease expires meanwhile, validation fails closed.
            return ()
        if not lost:
            return ()
        lost_ids = tuple(lost)
        with self._lock:
            for lease_id in lost_ids:
                self._request_ids.discard(lease_id)
                self._task_ids.discard(lease_id)
        self._notify_lease_lost(lost_ids)
        return lost_ids

    def _heartbeat_loop(self) -> None:
        interval = min(5.0, max(0.25, self.ttl_seconds / 3.0))
        while not self._closed:
            time.sleep(interval)
            self._renew_leases()
            with self._lock:
                if not self._request_ids and not self._task_ids:
                    self._heartbeat_thread = None
                    return

    def _lease_row(self, table: str, lease_id: str) -> tuple[int, float] | None:
        if table not in _LEASE_TABLES or not lease_id:
            return None
        connection = self._connect()
        try:
            row = connection.execute(
                f"SELECT fencing_token, expires_at FROM {table} WHERE lease_id=? AND owner=?",
                (lease_id, self.owner),
            ).fetchone()
            return (int(row[0]), float(row[1])) if row is not None else None
        except sqlite3.Error:
            return None
        finally:
            connection.close()

    def lease_fencing_token(self, lease_id: str, *, kind: str = "request") -> int | None:
        """Return the monotonic fencing token stored for a lease owned by this scheduler."""
        table = "request_leases" if kind == "request" else "task_leases"
        row = self._lease_row(table, lease_id)
        return row[0] if row is not None else None

    def _lease_valid(self, table: str, lease_id: str) -> bool:
        row = self._lease_row(table, lease_id)
        return row is not None and row[1] > self.clock()

    def request_lease_valid(self, lease_id: str) -> bool:
        """True only while the exact fencing token is unexpired and still stored."""
        return self._lease_valid("request_leases", lease_id)

    def task_lease_valid(self, lease_id: str) -> bool:
        return self._lease_valid("task_leases", lease_id)

    @staticmethod
    def _cancel(should_cancel: Callable[[], bool] | None) -> None:
        if should_cancel is not None and should_cancel():
            raise RequestCancelled(CANCEL_MESSAGE)

    def acquire_request(
        self,
        provider: str,
        model: str,
        policy: EffectiveRequestPolicy,
        *,
        emit: Callable[..., None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> str:
        """Wait for global/provider/model request capacity and return one lease id."""
        global_limit = policy.global_requests
        provider_limit = policy.provider_requests
        model_limit = policy.model_requests
        last_reason: str | None = None
        last_announced = 0.0
        lease_id = uuid4().hex
        while True:
            self._cancel(should_cancel)

            def attempt(connection: sqlite3.Connection):
                now = self.clock()
                connection.execute("DELETE FROM request_leases WHERE expires_at <= ?", (now,))
                active_global = connection.execute(
                    "SELECT COUNT(*) FROM request_leases"
                ).fetchone()[0]
                active_provider = connection.execute(
                    "SELECT COUNT(*) FROM request_leases WHERE provider=?", (provider,)
                ).fetchone()[0]
                active_model = connection.execute(
                    "SELECT COUNT(*) FROM request_leases WHERE provider=? AND model=?",
                    (provider, model),
                ).fetchone()[0]
                if active_global >= global_limit:
                    return "global_concurrency", active_global, active_provider, active_model
                if active_provider >= provider_limit:
                    return "provider_concurrency", active_global, active_provider, active_model
                if model_limit is not None and active_model >= model_limit:
                    return "model_concurrency", active_global, active_provider, active_model
                connection.execute(
                    "INSERT INTO request_leases "
                    "(lease_id, owner, pid, provider, model, acquired_at, expires_at, "
                    "fencing_token) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        lease_id,
                        self.owner,
                        os.getpid(),
                        provider,
                        model,
                        now,
                        now + self.ttl_seconds,
                        self._next_fencing_token(connection),
                    ),
                )
                return None, active_global, active_provider, active_model

            reason, active_global, active_provider, active_model = self._write(attempt)
            if reason is None:
                with self._lock:
                    self._request_ids.add(lease_id)
                self._start_heartbeat()
                return lease_id
            now = time.monotonic()
            if emit is not None and (reason != last_reason or now - last_announced >= 1.0):
                last_reason = reason
                last_announced = now
                emit(
                    "llm_request_waiting",
                    reason=reason,
                    active_global=active_global,
                    active_provider=active_provider,
                    active_model=active_model,
                    limit_global=global_limit,
                    limit_provider=provider_limit,
                    limit_model=model_limit,
                )
            time.sleep(0.05)

    def release_request(self, lease_id: str) -> None:
        with self._lock:
            self._request_ids.discard(lease_id)

        def release(connection: sqlite3.Connection) -> None:
            connection.execute(
                "DELETE FROM request_leases WHERE lease_id=? AND owner=?", (lease_id, self.owner)
            )

        try:
            self._write(release)
        except Exception:
            # Expiry eventually reclaims an unreleased row; never hide the request outcome.
            pass

    def request_stats(self, provider: str, model: str) -> SchedulerStats:
        connection = self._connect()
        try:
            now = self.clock()
            active_global = connection.execute(
                "SELECT COUNT(*) FROM request_leases WHERE expires_at > ?", (now,)
            ).fetchone()[0]
            active_provider = connection.execute(
                "SELECT COUNT(*) FROM request_leases WHERE expires_at > ? AND provider=?",
                (now, provider),
            ).fetchone()[0]
            active_model = connection.execute(
                "SELECT COUNT(*) FROM request_leases WHERE expires_at > ? AND provider=? AND model=?",
                (now, provider, model),
            ).fetchone()[0]
            return SchedulerStats(active_global, active_provider, active_model, 0, 0)
        finally:
            connection.close()

    def acquire_task(
        self,
        category: str,
        limit: int,
        *,
        project_id: str = "",
        emit: Callable[..., None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> str:
        """Wait for a task-category slot and return one lease id."""
        lease_id = uuid4().hex
        last_announced = 0.0
        waiting_reported = False
        while True:
            self._cancel(should_cancel)

            def attempt(connection: sqlite3.Connection):
                now = self.clock()
                connection.execute("DELETE FROM task_leases WHERE expires_at <= ?", (now,))
                active = connection.execute(
                    "SELECT COUNT(*) FROM task_leases WHERE category=?", (category,)
                ).fetchone()[0]
                if active >= limit:
                    return True, active
                connection.execute(
                    "INSERT INTO task_leases "
                    "(lease_id, owner, pid, category, project_id, acquired_at, expires_at, "
                    "fencing_token) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        lease_id,
                        self.owner,
                        os.getpid(),
                        category,
                        project_id,
                        now,
                        now + self.ttl_seconds,
                        self._next_fencing_token(connection),
                    ),
                )
                return False, active

            blocked, active = self._write(attempt)
            if not blocked:
                with self._lock:
                    self._task_ids.add(lease_id)
                self._start_heartbeat()
                if emit is not None and waiting_reported:
                    emit("llm_task_acquired", category=category, active=active)
                return lease_id
            now = time.monotonic()
            if emit is not None and (not waiting_reported or now - last_announced >= 1.0):
                waiting_reported = True
                last_announced = now
                emit(
                    "llm_task_waiting",
                    reason="task_concurrency",
                    category=category,
                    active=active,
                    limit=limit,
                )
            time.sleep(0.05)

    def release_task(self, lease_id: str) -> None:
        with self._lock:
            self._task_ids.discard(lease_id)

        def release(connection: sqlite3.Connection) -> None:
            connection.execute(
                "DELETE FROM task_leases WHERE lease_id=? AND owner=?", (lease_id, self.owner)
            )

        try:
            self._write(release)
        except Exception:
            pass

    @contextmanager
    def request_lease(
        self,
        provider: str,
        model: str,
        policy: EffectiveRequestPolicy,
        *,
        emit: Callable[..., None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ):
        lease_id = self.acquire_request(
            provider, model, policy, emit=emit, should_cancel=should_cancel
        )
        try:
            yield lease_id
        finally:
            self.release_request(lease_id)

    def close(self) -> None:
        self._closed = True
        with self._lock:
            request_ids = tuple(self._request_ids)
            task_ids = tuple(self._task_ids)
            self._request_ids.clear()
            self._task_ids.clear()
        if request_ids or task_ids:

            def release_all(connection: sqlite3.Connection) -> None:
                for lease_id in request_ids:
                    connection.execute(
                        "DELETE FROM request_leases WHERE lease_id=? AND owner=?",
                        (lease_id, self.owner),
                    )
                for lease_id in task_ids:
                    connection.execute(
                        "DELETE FROM task_leases WHERE lease_id=? AND owner=?",
                        (lease_id, self.owner),
                    )

            try:
                self._write(release_all)
            except Exception:
                pass
