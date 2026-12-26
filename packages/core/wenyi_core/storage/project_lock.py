"""Project-level single-writer lock and database lifecycle helpers.

The operating-system lock on ``.project.lock`` is the source of truth for occupancy.
A small owner record lives beside it for diagnostics only; a leftover record without
the OS lock is reported as stale and is replaced on the next acquisition. Processes
that exit or crash release the OS lock automatically, so a dead process never needs
manual lock-file deletion.
"""

from __future__ import annotations

import ctypes
import json
import os
import socket
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from .integrity import DatabaseIntegrityGuard
from .locks import FileLockHandle, LockReentryError, StorageBusyError

if TYPE_CHECKING:
    from .sqlite import SqliteStorage

PROJECT_LOCK_NAME = ".project.lock"
PROJECT_LOCK_OWNER_NAME = ".project.lock.owner.json"


@dataclass(frozen=True)
class LockOwner:
    """Diagnostic owner record written while the OS project lock is held."""

    pid: int
    host: str
    acquired_at: str
    project_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, raw: str) -> LockOwner | None:
        try:
            value = json.loads(raw)
        except (TypeError, ValueError):
            return None
        if not isinstance(value, dict):
            return None
        pid = value.get("pid")
        host = value.get("host")
        acquired_at = value.get("acquired_at")
        project_id = value.get("project_id")
        if (
            not isinstance(pid, int)
            or isinstance(pid, bool)
            or pid <= 0
            or not isinstance(host, str)
            or not isinstance(acquired_at, str)
            or (project_id is not None and not isinstance(project_id, str))
        ):
            return None
        return cls(pid, host, acquired_at, project_id)


@dataclass(frozen=True)
class ProjectLockState:
    """Result of inspecting a project lock without taking ownership."""

    status: Literal["free", "held", "stale"]
    owner: LockOwner | None
    lock_path: str
    owner_alive: bool | None = None

    @property
    def occupied(self) -> bool:
        return self.status == "held"


class ProjectBusyError(StorageBusyError):
    """Another live owner holds the project lock; the message names the owner."""

    code = "project_locked"

    def __init__(self, project_dir: str, owner: LockOwner | None = None, *, detail: str = ""):
        self.project_dir = project_dir
        self.owner = owner
        if owner is None:
            holder = "another process"
        else:
            holder = f"process {owner.pid} on {owner.host} since {owner.acquired_at}"
        message = (
            f"Project is locked by {holder}: {project_dir}. "
            "Close the other Wenyi window or wait for its task to finish, then retry."
        )
        if detail:
            message = f"{message} ({detail})"
        super().__init__(message)
        self.code = "project_locked"


def _process_alive(pid: int, host: str) -> bool | None:
    """Best-effort liveness for same-host diagnostic records only."""
    if host != socket.gethostname():
        return None
    if pid == os.getpid():
        return True
    if os.name == "nt":
        try:
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
            if not handle:
                return False
            try:
                exit_code = ctypes.c_ulong()
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return None
                return exit_code.value == 259  # STILL_ACTIVE
            finally:
                kernel32.CloseHandle(handle)
        except (AttributeError, OSError):
            return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return None
    return True


class ProjectLock(AbstractContextManager["ProjectLock"]):
    """Own one project's OS writer lock until released or the process exits."""

    def __init__(
        self,
        project_dir: str | Path,
        *,
        project_id: str | None = None,
        lock_name: str = PROJECT_LOCK_NAME,
    ) -> None:
        self.project_dir = os.path.abspath(str(project_dir))
        self.project_id = project_id
        self.lock_path = os.path.join(self.project_dir, lock_name)
        self.owner_path = os.path.join(self.project_dir, f"{lock_name}.owner.json")
        self._handle: FileLockHandle | None = None
        self._owner: LockOwner | None = None

    @property
    def owner(self) -> LockOwner | None:
        return self._owner

    @property
    def acquired(self) -> bool:
        return self._handle is not None

    def _read_owner(self) -> LockOwner | None:
        try:
            raw = Path(self.owner_path).read_text(encoding="utf-8")
        except OSError:
            return None
        return LockOwner.from_json(raw)

    def _write_owner(self) -> LockOwner:
        owner = LockOwner(
            pid=os.getpid(),
            host=socket.gethostname(),
            acquired_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            project_id=self.project_id,
        )
        temporary = Path(self.owner_path).with_name(
            Path(self.owner_path).name + f".{os.getpid()}.tmp"
        )
        try:
            temporary.write_text(
                json.dumps(owner.to_dict(), ensure_ascii=False) + "\n", encoding="utf-8"
            )
            os.replace(temporary, self.owner_path)
            self._owner = owner
        except OSError:
            self._owner = None
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
        return owner

    def acquire(self, *, blocking: bool = False, timeout_ms: int = 0) -> LockOwner | None:
        """Take the OS lock or raise :class:`ProjectBusyError` with owner guidance."""
        if self._handle is not None:
            return self._owner
        handle = FileLockHandle(self.lock_path)
        try:
            handle.acquire(blocking=blocking, timeout_ms=timeout_ms)
        except LockReentryError as error:
            owner = self._read_owner()
            raise ProjectBusyError(
                self.project_dir, owner, detail="this thread already holds the project lock"
            ) from error
        except StorageBusyError as error:
            owner = self._read_owner()
            raise ProjectBusyError(self.project_dir, owner) from error
        self._handle = handle
        self._write_owner()
        return self._owner

    def release(self) -> None:
        if self._handle is None:
            return
        try:
            try:
                Path(self.owner_path).unlink(missing_ok=True)
            except OSError:
                pass
        finally:
            handle, self._handle = self._handle, None
            self._owner = None
            handle.release()

    def __enter__(self) -> ProjectLock:
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.release()

    @classmethod
    def inspect(
        cls, project_dir: str | Path, *, lock_name: str = PROJECT_LOCK_NAME
    ) -> ProjectLockState:
        """Report free/held/stale while leaving ownership untouched."""
        directory = os.path.abspath(str(project_dir))
        lock_path = os.path.join(directory, lock_name)
        owner_path = os.path.join(directory, f"{lock_name}.owner.json")
        probe = cls(directory, lock_name=lock_name)
        owner = probe._read_owner()
        owner_record_present = os.path.exists(owner_path)
        if not os.path.isfile(lock_path):
            return ProjectLockState("stale" if owner_record_present else "free", owner, lock_path)
        handle = FileLockHandle(lock_path)
        try:
            handle.acquire(blocking=False)
        except StorageBusyError:
            return ProjectLockState(
                "held",
                owner,
                lock_path,
                _process_alive(owner.pid, owner.host) if owner is not None else None,
            )
        else:
            handle.release()
            return ProjectLockState("stale" if owner_record_present else "free", owner, lock_path)


@dataclass(frozen=True)
class ProjectDatabasePaths:
    """The on-disk relationship between a project directory and its state database."""

    project_dir: Path
    state: Path
    lock: Path
    owner: Path

    @classmethod
    def for_directory(cls, project_dir: str | Path) -> ProjectDatabasePaths:
        directory = Path(os.path.abspath(str(project_dir)))
        return cls(
            project_dir=directory,
            state=directory / "state.sqlite3",
            lock=directory / PROJECT_LOCK_NAME,
            owner=directory / PROJECT_LOCK_OWNER_NAME,
        )


class ProjectDatabase:
    """Own one project's state connection lifecycle and project lock.

    A host may keep this object for a task or a session. ``open`` is idempotent,
    ``close`` drains every connection, and ``remove_state`` is only allowed after
    closing connections while the project lock is held by the caller.
    """

    def __init__(
        self,
        project_dir: str | Path,
        *,
        project_id: str | None = None,
        integrity_guard: DatabaseIntegrityGuard | None = None,
    ) -> None:
        self.paths = ProjectDatabasePaths.for_directory(project_dir)
        self.project_id = project_id
        self.paths.project_dir.mkdir(parents=True, exist_ok=True)
        self._integrity_guard = integrity_guard
        self._storage: SqliteStorage | None = None
        self._lock: ProjectLock | None = None

    @property
    def storage(self) -> SqliteStorage | None:
        return self._storage

    def exists(self) -> bool:
        return self.paths.state.is_file()

    def acquire_lock(self, *, blocking: bool = False, timeout_ms: int = 0) -> ProjectLock:
        if self._lock is not None and self._lock.acquired:
            return self._lock
        lock = ProjectLock(self.paths.project_dir, project_id=self.project_id)
        lock.acquire(blocking=blocking, timeout_ms=timeout_ms)
        self._lock = lock
        return lock

    def release_lock(self) -> None:
        lock, self._lock = self._lock, None
        if lock is not None:
            lock.release()

    def open(
        self,
        *,
        create: bool = False,
        upgrade: bool | None = None,
    ) -> SqliteStorage:
        if self._storage is not None:
            if upgrade:
                self._storage.enable_upgrade()
            return self._storage
        from .sqlite import SqliteStorage

        storage = SqliteStorage(
            str(self.paths.project_dir),
            create=create,
            upgrade=upgrade,
            integrity_guard=self._integrity_guard,
        )
        self._storage = storage
        return storage

    def close(self) -> None:
        storage, self._storage = self._storage, None
        if storage is not None:
            storage.close_all()

    def remove_state(self) -> None:
        """Delete only the project's SQLite files after the caller closed connections.

        The caller must hold :meth:`acquire_lock`; the project directory, original
        EPUB and exports are owned by the host's project deletion workflow.
        """
        if self._storage is not None:
            raise RuntimeError("Close the project database before removing its state")
        if self._lock is None or not self._lock.acquired:
            raise RuntimeError("Hold the project lock before removing project state")
        for suffix in ("", "-wal", "-shm"):
            path = Path(f"{self.paths.state}{suffix}")
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        if self._integrity_guard is not None:
            self._integrity_guard.invalidate(str(self.paths.state))

    def __enter__(self) -> ProjectDatabase:
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()
        self.release_lock()


__all__ = [
    "LockOwner",
    "PROJECT_LOCK_NAME",
    "PROJECT_LOCK_OWNER_NAME",
    "ProjectBusyError",
    "ProjectDatabase",
    "ProjectDatabasePaths",
    "ProjectLock",
    "ProjectLockState",
]
