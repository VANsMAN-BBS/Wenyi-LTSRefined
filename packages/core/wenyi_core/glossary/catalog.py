"""Independent glossary catalog shared by multiple projects.

The catalog is a standalone SQLite file (``glossary/catalog.sqlite3``). A library
has one language pair; projects link to one or more libraries by logical ID with
no cross-file foreign key or cross-database transaction. Deleting a project
removes its links, never a shared library. Task snapshots are stored in the
project database as immutable artifact copies so an old task can still read the
exact terms it started with.

This first slice deliberately keeps one primary mapping per source per library.
The term identity and revision columns leave room for future senses and audit
without changing the file boundary or the project link model.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sqlite3
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol
from uuid import uuid4

from ..models.glossary import GlossaryTerm

SCHEMA_VERSION = 1
APPLICATION_ID = 0x5759474C  # "WYGL"
_SAFE_ID = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS glossary_libraries (
    library_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    source_lang TEXT NOT NULL,
    target_lang TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    archived_at TEXT
);
CREATE TABLE IF NOT EXISTS glossary_terms (
    term_id TEXT PRIMARY KEY,
    library_id TEXT NOT NULL REFERENCES glossary_libraries(library_id) ON DELETE RESTRICT,
    source TEXT NOT NULL,
    target TEXT NOT NULL,
    reading TEXT NOT NULL DEFAULT '',
    type TEXT NOT NULL DEFAULT 'term',
    gender TEXT NOT NULL DEFAULT '',
    aliases_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(aliases_json)),
    first_chapter INTEGER,
    note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ok',
    position INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (library_id, source)
);
CREATE INDEX IF NOT EXISTS glossary_terms_library_position
    ON glossary_terms(library_id, position);
CREATE TABLE IF NOT EXISTS glossary_project_links (
    project_id TEXT NOT NULL,
    library_id TEXT NOT NULL REFERENCES glossary_libraries(library_id) ON DELETE RESTRICT,
    priority INTEGER NOT NULL DEFAULT 100,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, library_id)
);
CREATE INDEX IF NOT EXISTS glossary_project_links_order
    ON glossary_project_links(project_id, enabled, priority, library_id);
CREATE INDEX IF NOT EXISTS glossary_project_links_library
    ON glossary_project_links(library_id);
"""


class GlossaryCatalogError(Exception):
    code = "glossary_catalog_error"


class GlossaryLibraryExistsError(GlossaryCatalogError):
    code = "glossary_library_exists"


class GlossaryLibraryInUseError(GlossaryCatalogError):
    code = "glossary_library_in_use"


class GlossaryTermConflictError(GlossaryCatalogError):
    code = "glossary_term_conflict"


class GlossarySnapshotConflict(GlossaryCatalogError):
    code = "glossary_snapshot_conflict"


class GlossarySnapshotCorrupt(GlossaryCatalogError):
    code = "glossary_snapshot_corrupt"


class GlossaryPinMissing(GlossaryCatalogError):
    code = "glossary_pin_missing"


@dataclass(frozen=True)
class GlossaryLibrary:
    library_id: str
    name: str
    source_lang: str
    target_lang: str
    description: str = ""
    revision: int = 0
    created_at: str = ""
    updated_at: str = ""
    archived_at: str | None = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> GlossaryLibrary:
        return cls(
            library_id=row["library_id"],
            name=row["name"],
            source_lang=row["source_lang"],
            target_lang=row["target_lang"],
            description=row["description"] or "",
            revision=row["revision"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            archived_at=row["archived_at"],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "library_id": self.library_id,
            "name": self.name,
            "source_lang": self.source_lang,
            "target_lang": self.target_lang,
            "description": self.description,
            "revision": self.revision,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "archived_at": self.archived_at,
        }


@dataclass(frozen=True)
class GlossaryProjectLink:
    project_id: str
    library_id: str
    priority: int = 100
    enabled: bool = True
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "library_id": self.library_id,
            "priority": self.priority,
            "enabled": self.enabled,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + "Z"


def _validate_id(value: str, label: str) -> str:
    if not isinstance(value, str) or not _SAFE_ID.match(value):
        raise ValueError(f"Invalid {label}: {value!r}")
    return value


def _term_dict(term: GlossaryTerm) -> dict[str, Any]:
    return {
        "source": term.source,
        "target": term.target,
        "reading": term.reading,
        "type": term.type,
        "gender": term.gender,
        "aliases": list(term.aliases),
        "first_chapter": term.first_chapter,
        "note": term.note,
        "status": term.status,
    }


def _term_from_dict(value: dict[str, Any]) -> GlossaryTerm:
    if not isinstance(value, dict):
        raise ValueError("Glossary term must be an object")
    source = value.get("source")
    target = value.get("target")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("Glossary term source must not be empty")
    if not isinstance(target, str) or not target.strip():
        raise ValueError("Glossary term target must not be empty")
    aliases = value.get("aliases") or []
    if isinstance(aliases, str):
        aliases = [item.strip() for item in aliases.split("|") if item.strip()]
    if not isinstance(aliases, list) or any(not isinstance(item, str) for item in aliases):
        raise ValueError("Glossary term aliases must be a list of strings")
    reading = value.get("reading") or ""
    type_ = value.get("type") or "term"
    gender = value.get("gender") or ""
    note = value.get("note") or ""
    status = value.get("status") or "ok"
    first = value.get("first_chapter")
    if first is not None and (not isinstance(first, int) or isinstance(first, bool)):
        raise ValueError("Glossary term first_chapter must be an integer or null")
    for label, item in (
        ("reading", reading),
        ("type", type_),
        ("gender", gender),
        ("note", note),
        ("status", status),
    ):
        if not isinstance(item, str):
            raise ValueError(f"Glossary term {label} must be a string")
    return GlossaryTerm(
        source=source.strip(),
        target=target.strip(),
        reading=reading,
        type=type_,
        gender=gender,
        aliases=[item.strip() for item in aliases if item.strip()],
        first_chapter=first,
        note=note,
        status=status,
    )


@dataclass(frozen=True)
class GlossarySnapshot:
    """Immutable project-visible terms captured at a task boundary."""

    project_id: str
    terms: tuple[GlossaryTerm, ...]
    digest: str
    libraries: dict[str, int]
    created_at: str

    @classmethod
    def create(
        cls,
        project_id: str,
        terms: Iterable[GlossaryTerm],
        libraries: dict[str, int] | None = None,
        *,
        created_at: str | None = None,
    ) -> GlossarySnapshot:
        ordered = tuple(terms)
        material = {
            "schema_version": 1,
            "project_id": project_id,
            "libraries": dict(sorted((libraries or {}).items())),
            "terms": [_term_dict(term) for term in ordered],
        }
        digest = hashlib.sha256(
            json.dumps(material, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
                "utf-8"
            )
        ).hexdigest()
        return cls(
            project_id=project_id,
            terms=ordered,
            digest=digest,
            libraries=dict(libraries or {}),
            created_at=created_at or _now(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "project_id": self.project_id,
            "digest": self.digest,
            "libraries": dict(self.libraries),
            "created_at": self.created_at,
            "terms": [_term_dict(term) for term in self.terms],
        }

    @classmethod
    def from_dict(cls, value: Any) -> GlossarySnapshot:
        if not isinstance(value, dict) or value.get("schema_version") != 1:
            raise GlossarySnapshotCorrupt("Unsupported glossary snapshot format")
        project_id = value.get("project_id")
        digest = value.get("digest")
        libraries = value.get("libraries")
        created_at = value.get("created_at")
        raw_terms = value.get("terms")
        if (
            not isinstance(project_id, str)
            or not isinstance(digest, str)
            or not isinstance(libraries, dict)
            or not isinstance(created_at, str)
            or not isinstance(raw_terms, list)
        ):
            raise GlossarySnapshotCorrupt("Glossary snapshot is missing required fields")
        try:
            terms = tuple(_term_from_dict(item) for item in raw_terms)
        except (TypeError, ValueError) as error:
            raise GlossarySnapshotCorrupt(str(error)) from error
        if not all(
            isinstance(key, str) and isinstance(value, int) and not isinstance(value, bool)
            for key, value in libraries.items()
        ):
            raise GlossarySnapshotCorrupt("Glossary snapshot library revisions are invalid")
        snapshot = cls.create(project_id, terms, libraries, created_at=created_at)
        if snapshot.digest != digest:
            raise GlossarySnapshotCorrupt("Glossary snapshot digest does not match its rows")
        return snapshot


class _ArtifactStore(Protocol):
    def read_artifact(self, key: str) -> Any | None: ...
    def write_artifact(self, key: str, value: Any) -> None: ...


PIN_PREFIX = "glossary/task-pins/"


def pin_task_glossary(
    store: _ArtifactStore, task_id: str, snapshot: GlossarySnapshot
) -> GlossarySnapshot:
    """Persist one immutable task snapshot inside the project database.

    Repeating the same pin is idempotent. A different snapshot for the same task
    identity is rejected instead of silently changing what an interrupted task saw.
    """
    _validate_id(task_id, "task id")
    key = f"{PIN_PREFIX}{task_id}.json"
    existing = store.read_artifact(key)
    if existing is not None:
        saved = GlossarySnapshot.from_dict(existing)
        if saved.digest != snapshot.digest:
            raise GlossarySnapshotConflict(
                f"Task {task_id} already has glossary snapshot {saved.digest}; "
                f"refusing to replace it with {snapshot.digest}"
            )
        return saved
    store.write_artifact(key, snapshot.to_dict())
    return snapshot


def load_task_glossary_pin(store: _ArtifactStore, task_id: str) -> GlossarySnapshot | None:
    _validate_id(task_id, "task id")
    value = store.read_artifact(f"{PIN_PREFIX}{task_id}.json")
    return GlossarySnapshot.from_dict(value) if value is not None else None


def _overlay_key(task_id: str) -> str:
    return f"{PIN_PREFIX}{task_id}.extracted.json"


def load_task_glossary_overlay(store: _ArtifactStore, task_id: str) -> tuple[GlossaryTerm, ...]:
    """Return terms inserted by this task without changing its immutable admission pin."""
    _validate_id(task_id, "task id")
    value = store.read_artifact(_overlay_key(task_id))
    if value is None:
        return ()
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        raise GlossarySnapshotCorrupt("Unsupported task glossary overlay format")
    raw_terms = value.get("terms")
    if not isinstance(raw_terms, list):
        raise GlossarySnapshotCorrupt("Task glossary overlay is missing its terms")
    try:
        return tuple(_term_from_dict(item) for item in raw_terms)
    except (TypeError, ValueError) as error:
        raise GlossarySnapshotCorrupt(str(error)) from error


def record_task_glossary_overlay(
    store: _ArtifactStore, task_id: str, terms: Iterable[GlossaryTerm]
) -> tuple[GlossaryTerm, ...]:
    """Append task-extracted terms by source; existing overlay entries stay fixed."""
    _validate_id(task_id, "task id")
    current = list(load_task_glossary_overlay(store, task_id))
    seen = {term.source for term in current}
    changed = False
    for term in terms:
        if term.source not in seen:
            current.append(term)
            seen.add(term.source)
            changed = True
    if changed:
        store.write_artifact(
            _overlay_key(task_id),
            {"schema_version": 1, "terms": [_term_dict(term) for term in current]},
        )
    return tuple(current)


def copy_task_glossary_overlay(
    store: _ArtifactStore, source_task_id: str, task_id: str
) -> tuple[GlossaryTerm, ...]:
    """Copy task-owned extracted terms onto a resume identity."""
    _validate_id(source_task_id, "source task id")
    _validate_id(task_id, "task id")
    terms = load_task_glossary_overlay(store, source_task_id)
    if terms:
        store.write_artifact(
            _overlay_key(task_id),
            {"schema_version": 1, "terms": [_term_dict(term) for term in terms]},
        )
    return terms


class GlossaryCatalog:
    """SQLite repository for independent libraries and project links."""

    def __init__(self, path: str | Path, *, initialize: bool = True) -> None:
        self.path = Path(path)
        if initialize:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        elif not self.path.is_file():
            raise FileNotFoundError(self.path)
        self._tx_depth = 0
        self._conn = sqlite3.connect(str(self.path), isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        try:
            self._conn.execute("PRAGMA busy_timeout = 5000")
            self._conn.execute("PRAGMA foreign_keys = ON")
            if initialize:
                self._conn.execute("PRAGMA journal_mode = WAL")
                self._conn.execute("PRAGMA synchronous = FULL")
                report = self._conn.execute("PRAGMA quick_check").fetchone()
                if report is None or report[0] != "ok":
                    raise GlossaryCatalogError(f"Glossary catalog integrity check failed: {report}")
                self._initialize_schema()
            else:
                self._check_version()
        except BaseException:
            self._conn.close()
            raise

    def _initialize_schema(self) -> None:
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise GlossaryCatalogError(
                f"Glossary catalog schema {version} is newer than supported {SCHEMA_VERSION}"
            )
        with self.transaction():
            if (
                self._conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='glossary_libraries'"
                ).fetchone()
                is None
            ):
                for statement in _SCHEMA.split(";"):
                    if statement.strip():
                        self._conn.execute(statement)
                self._conn.execute(f"PRAGMA application_id = {APPLICATION_ID}")
                self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        self._check_version()

    def _check_version(self) -> None:
        if self._conn.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise GlossaryCatalogError("Not a Wenyi glossary catalog")
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise GlossaryCatalogError(
                f"Glossary catalog schema {version} is newer than supported {SCHEMA_VERSION}"
            )
        if version != SCHEMA_VERSION:
            raise GlossaryCatalogError(f"Unsupported glossary catalog schema version: {version}")

    @contextmanager
    def transaction(self) -> Iterator[None]:
        depth = self._tx_depth
        savepoint = f"glossary_{depth}"
        self._conn.execute("BEGIN IMMEDIATE" if depth == 0 else f"SAVEPOINT {savepoint}")
        self._tx_depth += 1
        try:
            yield
        except BaseException:
            if depth == 0:
                self._conn.rollback()
            else:
                self._conn.execute(f"ROLLBACK TO {savepoint}")
                self._conn.execute(f"RELEASE {savepoint}")
            raise
        finally:
            self._tx_depth -= 1
        if depth == 0:
            self._conn.commit()
        else:
            self._conn.execute(f"RELEASE {savepoint}")

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> GlossaryCatalog:
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    # Libraries.
    def create_library(
        self,
        name: str,
        source_lang: str,
        target_lang: str,
        *,
        description: str = "",
        library_id: str | None = None,
    ) -> GlossaryLibrary:
        name = name.strip()
        source_lang = source_lang.strip()
        target_lang = target_lang.strip()
        if not name or not source_lang or not target_lang:
            raise ValueError("Glossary library name and language pair are required")
        if source_lang.casefold() == target_lang.casefold():
            raise ValueError("Glossary library source and target languages must differ")
        identifier = library_id or f"glib_{uuid4().hex[:16]}"
        _validate_id(identifier, "library id")
        now = _now()
        with self.transaction():
            if self._conn.execute(
                "SELECT 1 FROM glossary_libraries WHERE library_id=?", (identifier,)
            ).fetchone():
                raise GlossaryLibraryExistsError(f"Glossary library already exists: {identifier}")
            self._conn.execute(
                "INSERT INTO glossary_libraries "
                "(library_id, name, source_lang, target_lang, description, revision, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, 0, ?, ?)",
                (identifier, name, source_lang, target_lang, description, now, now),
            )
        return self.get_library(identifier)

    def get_library(self, library_id: str) -> GlossaryLibrary:
        row = self._conn.execute(
            "SELECT * FROM glossary_libraries WHERE library_id=?", (library_id,)
        ).fetchone()
        if row is None:
            raise KeyError(library_id)
        return GlossaryLibrary.from_row(row)

    def list_libraries(self, *, include_archived: bool = False) -> list[GlossaryLibrary]:
        sql = "SELECT * FROM glossary_libraries"
        if not include_archived:
            sql += " WHERE archived_at IS NULL"
        rows = self._conn.execute(sql + " ORDER BY name COLLATE NOCASE, library_id").fetchall()
        return [GlossaryLibrary.from_row(row) for row in rows]

    def update_library(
        self,
        library_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        source_lang: str | None = None,
        target_lang: str | None = None,
    ) -> GlossaryLibrary:
        current = self.get_library(library_id)
        new_name = current.name if name is None else name.strip()
        new_description = current.description if description is None else description
        new_source = current.source_lang if source_lang is None else source_lang.strip()
        new_target = current.target_lang if target_lang is None else target_lang.strip()
        if not new_name or not new_source or not new_target:
            raise ValueError("Glossary library name and language pair are required")
        if new_source.casefold() == new_target.casefold():
            raise ValueError("Glossary library source and target languages must differ")
        if (new_name, new_description, new_source, new_target) == (
            current.name,
            current.description,
            current.source_lang,
            current.target_lang,
        ):
            return current
        with self.transaction():
            self._conn.execute(
                "UPDATE glossary_libraries SET name=?, description=?, source_lang=?, "
                "target_lang=?, revision=revision+1, updated_at=? WHERE library_id=?",
                (new_name, new_description, new_source, new_target, _now(), library_id),
            )
        return self.get_library(library_id)

    def archive_library(self, library_id: str) -> bool:
        with self.transaction():
            cursor = self._conn.execute(
                "UPDATE glossary_libraries SET archived_at=COALESCE(archived_at, ?), "
                "updated_at=?, revision=revision+1 WHERE library_id=?",
                (_now(), _now(), library_id),
            )
            return cursor.rowcount > 0

    # Terms.
    def _bump_library(self, library_id: str) -> None:
        self._conn.execute(
            "UPDATE glossary_libraries SET revision=revision+1, updated_at=? WHERE library_id=?",
            (_now(), library_id),
        )

    def list_terms(self, library_id: str) -> list[GlossaryTerm]:
        rows = self._conn.execute(
            "SELECT * FROM glossary_terms WHERE library_id=? ORDER BY position, term_id",
            (library_id,),
        ).fetchall()
        return [
            GlossaryTerm(
                source=row["source"],
                target=row["target"],
                reading=row["reading"] or "",
                type=row["type"] or "term",
                gender=row["gender"] or "",
                aliases=json.loads(row["aliases_json"] or "[]"),
                first_chapter=row["first_chapter"],
                note=row["note"] or "",
                status=row["status"] or "ok",
            )
            for row in rows
        ]

    def list_term_rows(self, library_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM glossary_terms WHERE library_id=? ORDER BY position, term_id",
            (library_id,),
        ).fetchall()
        return [
            {
                "term_id": row["term_id"],
                "library_id": row["library_id"],
                "position": row["position"],
                "term": _term_dict(
                    GlossaryTerm(
                        source=row["source"],
                        target=row["target"],
                        reading=row["reading"] or "",
                        type=row["type"] or "term",
                        gender=row["gender"] or "",
                        aliases=json.loads(row["aliases_json"] or "[]"),
                        first_chapter=row["first_chapter"],
                        note=row["note"] or "",
                        status=row["status"] or "ok",
                    )
                ),
            }
            for row in rows
        ]

    def get_term(self, library_id: str, source: str) -> GlossaryTerm | None:
        row = self._conn.execute(
            "SELECT * FROM glossary_terms WHERE library_id=? AND source=?",
            (library_id, source),
        ).fetchone()
        if row is None:
            return None
        return GlossaryTerm(
            source=row["source"],
            target=row["target"],
            reading=row["reading"] or "",
            type=row["type"] or "term",
            gender=row["gender"] or "",
            aliases=json.loads(row["aliases_json"] or "[]"),
            first_chapter=row["first_chapter"],
            note=row["note"] or "",
            status=row["status"] or "ok",
        )

    def upsert_term(
        self,
        library_id: str,
        term: GlossaryTerm,
        *,
        overwrite: bool = False,
    ) -> str:
        """Insert or update one term; conflicting target requires explicit overwrite."""
        if not isinstance(term, GlossaryTerm) or not term.source.strip() or not term.target.strip():
            raise ValueError("Glossary term source and target must not be empty")
        now = _now()
        with self.transaction():
            library = self.get_library(library_id)
            if library.archived_at is not None:
                raise GlossaryCatalogError(f"Glossary library is archived: {library_id}")
            row = self._conn.execute(
                "SELECT * FROM glossary_terms WHERE library_id=? AND source=?",
                (library_id, term.source),
            ).fetchone()
            if row is None:
                position = self._conn.execute(
                    "SELECT COALESCE(MAX(position), -1) + 1 FROM glossary_terms WHERE library_id=?",
                    (library_id,),
                ).fetchone()[0]
                self._conn.execute(
                    "INSERT INTO glossary_terms "
                    "(term_id, library_id, source, target, reading, type, gender, aliases_json, "
                    "first_chapter, note, status, position, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        f"term_{uuid4().hex[:16]}",
                        library_id,
                        term.source,
                        term.target,
                        term.reading,
                        term.type,
                        term.gender,
                        json.dumps(term.aliases, ensure_ascii=False),
                        term.first_chapter,
                        term.note,
                        term.status,
                        position,
                        now,
                        now,
                    ),
                )
                self._bump_library(library_id)
                return "inserted"
            same = (
                row["target"],
                row["reading"] or "",
                row["type"] or "term",
                row["gender"] or "",
                json.loads(row["aliases_json"] or "[]"),
                row["first_chapter"],
                row["note"] or "",
                row["status"] or "ok",
            ) == (
                term.target,
                term.reading,
                term.type,
                term.gender,
                term.aliases,
                term.first_chapter,
                term.note,
                term.status,
            )
            if same:
                return "unchanged"
            if row["target"] != term.target and not overwrite:
                raise GlossaryTermConflictError(
                    f"Glossary term {term.source!r} already maps to {row['target']!r} "
                    f"in library {library_id}; explicit overwrite is required"
                )
            self._conn.execute(
                "UPDATE glossary_terms SET target=?, reading=?, type=?, gender=?, aliases_json=?, "
                "first_chapter=?, note=?, status=?, updated_at=? "
                "WHERE library_id=? AND source=?",
                (
                    term.target,
                    term.reading,
                    term.type,
                    term.gender,
                    json.dumps(term.aliases, ensure_ascii=False),
                    term.first_chapter,
                    term.note,
                    term.status,
                    now,
                    library_id,
                    term.source,
                ),
            )
            self._bump_library(library_id)
            return "updated"

    def delete_term(self, library_id: str, source: str) -> bool:
        with self.transaction():
            cursor = self._conn.execute(
                "DELETE FROM glossary_terms WHERE library_id=? AND source=?", (library_id, source)
            )
            if cursor.rowcount:
                self._bump_library(library_id)
            return cursor.rowcount > 0

    def update_term(self, library_id: str, source: str, term: GlossaryTerm) -> str:
        """Update one term in place; renaming source is atomic and keeps the row ID."""
        if not isinstance(term, GlossaryTerm) or not term.source.strip() or not term.target.strip():
            raise ValueError("Glossary term source and target must not be empty")
        now = _now()
        with self.transaction():
            library = self.get_library(library_id)
            if library.archived_at is not None:
                raise GlossaryCatalogError(f"Glossary library is archived: {library_id}")
            row = self._conn.execute(
                "SELECT * FROM glossary_terms WHERE library_id=? AND source=?",
                (library_id, source),
            ).fetchone()
            if row is None:
                raise KeyError(source)
            if (
                term.source != source
                and self._conn.execute(
                    "SELECT 1 FROM glossary_terms WHERE library_id=? AND source=?",
                    (library_id, term.source),
                ).fetchone()
            ):
                raise GlossaryTermConflictError(
                    f"Glossary term {term.source!r} already exists in library {library_id}"
                )
            self._conn.execute(
                "UPDATE glossary_terms SET source=?, target=?, reading=?, type=?, gender=?, "
                "aliases_json=?, first_chapter=?, note=?, status=?, updated_at=? "
                "WHERE library_id=? AND source=?",
                (
                    term.source.strip(),
                    term.target.strip(),
                    term.reading,
                    term.type,
                    term.gender,
                    json.dumps(term.aliases, ensure_ascii=False),
                    term.first_chapter,
                    term.note,
                    term.status,
                    now,
                    library_id,
                    source,
                ),
            )
            self._bump_library(library_id)
        return "updated"

    def import_terms(
        self,
        library_id: str,
        terms: Iterable[GlossaryTerm | dict[str, Any]],
        *,
        on_conflict: Literal["skip", "replace", "error"] = "skip",
    ) -> dict[str, int]:
        counts = {"imported": 0, "updated": 0, "unchanged": 0, "skipped": 0, "conflicts": 0}
        with self.transaction():
            for item in terms:
                term = item if isinstance(item, GlossaryTerm) else _term_from_dict(item)
                try:
                    status = self.upsert_term(library_id, term, overwrite=on_conflict == "replace")
                except GlossaryTermConflictError:
                    if on_conflict == "error":
                        raise
                    counts["conflicts"] += 1
                    counts["skipped"] += 1
                    continue
                if status == "inserted":
                    counts["imported"] += 1
                elif status == "updated":
                    counts["updated"] += 1
                else:
                    counts["unchanged"] += 1
        return counts

    def export_library(self, library_id: str, *, format: Literal["json", "csv"] = "json") -> str:
        library = self.get_library(library_id)
        terms = self.list_terms(library_id)
        if format == "csv":
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(
                ["source", "target", "reading", "type", "gender", "aliases", "note", "status"]
            )
            for term in terms:
                writer.writerow(
                    [
                        term.source,
                        term.target,
                        term.reading,
                        term.type,
                        term.gender,
                        "|".join(term.aliases),
                        term.note,
                        term.status,
                    ]
                )
            return buffer.getvalue()
        return json.dumps(
            {
                "schema_version": 1,
                "library": library.to_dict(),
                "terms": [_term_dict(term) for term in terms],
            },
            ensure_ascii=False,
            indent=2,
        )

    def import_library(
        self,
        name: str,
        source_lang: str,
        target_lang: str,
        data: str,
        *,
        format: Literal["json", "csv"] = "json",
        description: str = "",
        library_id: str | None = None,
        on_conflict: Literal["skip", "replace", "error"] = "skip",
    ) -> tuple[GlossaryLibrary, dict[str, int]]:
        if format == "csv":
            reader = csv.DictReader(io.StringIO(data.lstrip("\ufeff")))
            raw_terms: list[dict[str, Any]] = []
            for row in reader:
                if not row.get("source") and not row.get("target"):
                    continue
                raw_terms.append(
                    {
                        "source": row.get("source", ""),
                        "target": row.get("target", ""),
                        "reading": row.get("reading", ""),
                        "type": row.get("type", "term"),
                        "gender": row.get("gender", ""),
                        "aliases": row.get("aliases", ""),
                        "note": row.get("note", ""),
                        "status": row.get("status", "ok"),
                    }
                )
        else:
            payload = json.loads(data.lstrip("\ufeff"))
            if isinstance(payload, dict):
                raw_terms = payload.get("terms")
                description = description or str(payload.get("description") or "")
                if not isinstance(raw_terms, list):
                    raise ValueError("Glossary import JSON must contain a terms list")
            elif isinstance(payload, list):
                raw_terms = payload
            else:
                raise ValueError("Glossary import JSON must be an object or a list")
        terms = [_term_from_dict(item) for item in raw_terms]
        with self.transaction():
            library = self.create_library(
                name,
                source_lang,
                target_lang,
                description=description,
                library_id=library_id,
            )
            counts = self.import_terms(library.library_id, terms, on_conflict=on_conflict)
        return self.get_library(library.library_id), counts

    def delete_library(self, library_id: str, *, force: bool = False) -> bool:
        with self.transaction():
            links = self._conn.execute(
                "SELECT COUNT(*) FROM glossary_project_links WHERE library_id=?", (library_id,)
            ).fetchone()[0]
            if links and not force:
                raise GlossaryLibraryInUseError(
                    f"Glossary library {library_id} is linked to {links} project(s); "
                    "unlink them or pass force=True"
                )
            if force:
                self._conn.execute(
                    "DELETE FROM glossary_project_links WHERE library_id=?", (library_id,)
                )
            self._conn.execute("DELETE FROM glossary_terms WHERE library_id=?", (library_id,))
            cursor = self._conn.execute(
                "DELETE FROM glossary_libraries WHERE library_id=?", (library_id,)
            )
            return cursor.rowcount > 0

    # Project links.
    def link_project(
        self,
        project_id: str,
        library_id: str,
        *,
        priority: int = 100,
        enabled: bool = True,
    ) -> GlossaryProjectLink:
        _validate_id(project_id, "project id")
        _validate_id(library_id, "library id")
        if (
            isinstance(priority, bool)
            or not isinstance(priority, int)
            or not 0 <= priority <= 10000
        ):
            raise ValueError("Glossary link priority must be an integer between 0 and 10000")
        now = _now()
        with self.transaction():
            library = self.get_library(library_id)
            if library.archived_at is not None:
                raise GlossaryCatalogError(f"Glossary library is archived: {library_id}")
            existing = self._conn.execute(
                "SELECT * FROM glossary_project_links WHERE project_id=? AND library_id=?",
                (project_id, library_id),
            ).fetchone()
            if existing is None:
                self._conn.execute(
                    "INSERT INTO glossary_project_links "
                    "(project_id, library_id, priority, enabled, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (project_id, library_id, priority, int(enabled), now, now),
                )
            else:
                self._conn.execute(
                    "UPDATE glossary_project_links SET priority=?, enabled=?, updated_at=? "
                    "WHERE project_id=? AND library_id=?",
                    (priority, int(enabled), now, project_id, library_id),
                )
        return GlossaryProjectLink(project_id, library_id, priority, enabled, now, now)

    def unlink_project(self, project_id: str, library_id: str) -> bool:
        with self.transaction():
            cursor = self._conn.execute(
                "DELETE FROM glossary_project_links WHERE project_id=? AND library_id=?",
                (project_id, library_id),
            )
            return cursor.rowcount > 0

    def unlink_all_for_project(self, project_id: str) -> int:
        with self.transaction():
            cursor = self._conn.execute(
                "DELETE FROM glossary_project_links WHERE project_id=?", (project_id,)
            )
            return cursor.rowcount

    def project_links(self, project_id: str) -> list[GlossaryProjectLink]:
        rows = self._conn.execute(
            "SELECT * FROM glossary_project_links WHERE project_id=? ORDER BY priority, library_id",
            (project_id,),
        ).fetchall()
        return [
            GlossaryProjectLink(
                project_id=row["project_id"],
                library_id=row["library_id"],
                priority=row["priority"],
                enabled=bool(row["enabled"]),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    def library_projects(self, library_id: str) -> list[str]:
        rows = self._conn.execute(
            "SELECT project_id FROM glossary_project_links WHERE library_id=? ORDER BY project_id",
            (library_id,),
        ).fetchall()
        return [row["project_id"] for row in rows]

    def merged_terms(
        self,
        project_id: str,
        *,
        local_terms: Iterable[GlossaryTerm] = (),
        include_disabled: bool = False,
    ) -> list[GlossaryTerm]:
        """Project view: fixed local terms first, then enabled links by priority."""
        result: list[GlossaryTerm] = []
        seen: set[str] = set()
        for term in local_terms:
            key = term.source.strip().casefold()
            if key and key not in seen:
                seen.add(key)
                result.append(term)
        for link in self.project_links(project_id):
            if not link.enabled and not include_disabled:
                continue
            for term in self.list_terms(link.library_id):
                key = term.source.strip().casefold()
                if key and key not in seen:
                    seen.add(key)
                    result.append(term)
        return result

    def snapshot_project(
        self,
        project_id: str,
        *,
        local_terms: Iterable[GlossaryTerm] = (),
    ) -> GlossarySnapshot:
        links = [link for link in self.project_links(project_id) if link.enabled]
        libraries = {link.library_id: self.get_library(link.library_id).revision for link in links}
        return GlossarySnapshot.create(
            project_id,
            self.merged_terms(project_id, local_terms=local_terms),
            libraries,
        )


__all__ = [
    "APPLICATION_ID",
    "PIN_PREFIX",
    "SCHEMA_VERSION",
    "GlossaryCatalog",
    "GlossaryCatalogError",
    "GlossaryLibrary",
    "GlossaryLibraryExistsError",
    "GlossaryPinMissing",
    "GlossaryLibraryInUseError",
    "GlossaryProjectLink",
    "GlossarySnapshot",
    "GlossarySnapshotConflict",
    "GlossarySnapshotCorrupt",
    "GlossaryTermConflictError",
    "load_task_glossary_pin",
    "pin_task_glossary",
]
