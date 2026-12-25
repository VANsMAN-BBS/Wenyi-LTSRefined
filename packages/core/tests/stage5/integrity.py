"""Generic state integrity snapshots, comparisons and read-only checks for Stage 5.

The helpers use only the public storage protocol, so the same inspection runs against
FileStorage and SqliteStorage. Findings distinguish data that is missing, written but
uncommitted, internally inconsistent, changed unexpectedly or caused by the inspection
itself (tool_caused). Real-sample verification helpers are read-only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import time
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from wenyi_core.llm.usage import validate_usage
from wenyi_core.storage.file import FileStorage
from wenyi_core.storage.sqlite import SqliteStorage

CATEGORIES = ("missing", "uncommitted", "inconsistent", "tool_caused", "changed")

_RESERVED_SNAPSHOT_KEYS = {
    "manifest.json",
    "usage.json",
    "usage-pending.json",
    "events.jsonl",
    "initializing.json",
    ".initializing.json",
}


def canonical_digest(value: Any) -> str:
    """Hash JSON-like data independently of dictionary order and formatting."""
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def file_sha256(path: str | Path) -> str:
    """Stream a file SHA-256 without loading large database files into memory."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def backend_name(store: Any) -> str:
    if isinstance(store, SqliteStorage):
        return "sqlite"
    if isinstance(store, FileStorage):
        return "file"
    return type(store).__name__.lower()


def _run_dir(store: Any) -> str:
    return str(getattr(store, "run_dir"))


def _state_signature(run_dir: str) -> dict[str, tuple[int, int]]:
    root = Path(run_dir)
    if not root.is_dir():
        return {}
    signature: dict[str, tuple[int, int]] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        # OS lock files and SQLite's shared-memory lock index carry lock bookkeeping,
        # not persisted workflow state; normal public reads update them transiently.
        if path.name.endswith((".lock", "-shm")):
            continue
        try:
            stat = path.stat()
        except FileNotFoundError:
            continue
        if path.name.endswith("-wal") and stat.st_size == 0:
            # SQLite may create an empty WAL when a read-only opener connects; no data changed.
            continue
        signature[path.relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return signature


def _signature_diff(
    before: dict[str, tuple[int, int]], after: dict[str, tuple[int, int]]
) -> dict[str, list[str]]:
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    changed = sorted(key for key in set(before) & set(after) if before[key] != after[key])
    return {"added": added, "removed": removed, "changed": changed}


def _safe_read(callable_, *, default: Any = None) -> Any:
    try:
        return callable_()
    except FileNotFoundError:
        return default
    except Exception as error:  # noqa: BLE001 - snapshots record inspection errors as findings
        return {"__snapshot_error__": f"{type(error).__name__}: {error}"}


def _term_payload(term: Any) -> dict[str, Any]:
    if is_dataclass(term):
        return asdict(term)
    if hasattr(term, "model_dump"):
        return term.model_dump()
    return dict(vars(term))


def _normalized_event(row: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in row.items() if not key.startswith("_")}


def _pending_flags(store: Any) -> dict[str, bool]:
    def read(key: str) -> bool:
        try:
            return store.read_artifact(key) is not None
        except Exception:  # noqa: BLE001 - a corrupt pending marker is still pending evidence
            return True

    return {
        "usage_pending": read("usage-pending.json"),
        "initializing": read("initializing.json") or read(".initializing.json"),
    }


def _collect_snapshot(store: Any) -> dict[str, Any]:
    backend = backend_name(store)
    exists = bool(_safe_read(store.exists, default=False))
    raw_manifest = _safe_read(store.load_manifest, default=None)
    manifest_error = None
    if isinstance(raw_manifest, dict) and "__snapshot_error__" in raw_manifest:
        manifest_error = raw_manifest["__snapshot_error__"]
        raw_manifest = None
    manifest: dict[str, Any] = {"present": isinstance(raw_manifest, dict)}
    if manifest_error:
        manifest["error"] = manifest_error
    chapters: dict[str, dict[str, Any]] = {}
    if isinstance(raw_manifest, dict):
        manifest.update(
            {
                "sha256": canonical_digest(raw_manifest),
                "title": raw_manifest.get("title"),
                "initialized": raw_manifest.get("initialized"),
                "source_sha256": raw_manifest.get("source_sha256"),
                "chapter_count": len(raw_manifest.get("chapters") or []),
            }
        )
        entries = raw_manifest.get("chapters")
        if isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                index = entry.get("index")
                if not isinstance(index, int) or isinstance(index, bool):
                    continue
                item: dict[str, Any] = {"manifest_status": entry.get("status")}
                chapter = _safe_read(lambda ci=index: store.load_chapter(ci), default=None)
                if isinstance(chapter, dict) and "__snapshot_error__" in chapter:
                    item["error"] = chapter["__snapshot_error__"]
                elif chapter is None:
                    item["missing"] = True
                else:
                    item.update(
                        {
                            "sha256": canonical_digest(chapter.model_dump()),
                            "index": chapter.index,
                            "segments": len(chapter.segments),
                            "targets": sum(s.target is not None for s in chapter.segments),
                        }
                    )
                chapters[str(index)] = item
    elif raw_manifest is not None and not isinstance(raw_manifest, dict):
        manifest["error"] = f"manifest is {type(raw_manifest).__name__}, not an object"

    stats = _safe_read(store.stats, default=None)
    terms = _safe_read(store.all_terms, default=None)
    term_map: dict[str, str] = {}
    terms_error = None
    if isinstance(terms, list):
        for term in terms:
            term_map[str(getattr(term, "source", ""))] = canonical_digest(_term_payload(term))
    elif isinstance(terms, dict) and "__snapshot_error__" in terms:
        terms_error = terms["__snapshot_error__"]
    conflicts = _safe_read(store.open_conflicts, default=None)
    glossary = {
        "stats": stats,
        "terms": term_map,
        "terms_error": terms_error,
        "open_conflicts": len(conflicts) if isinstance(conflicts, list) else None,
    }

    raw_usage = _safe_read(store.load_usage, default=None)
    usage: dict[str, Any] = {"present": isinstance(raw_usage, dict)}
    if isinstance(raw_usage, dict):
        totals = raw_usage.get("totals") if isinstance(raw_usage.get("totals"), dict) else {}
        usage.update(
            {
                "sha256": canonical_digest(raw_usage),
                "schema_version": raw_usage.get("schema_version"),
                "calls": totals.get("calls"),
                "total_tokens": totals.get("total_tokens"),
            }
        )

    events = _safe_read(lambda: store.list_events(limit=0), default=[])
    normalized_events = (
        [_normalized_event(row) for row in events if isinstance(row, dict)]
        if isinstance(events, list)
        else []
    )

    latest_review = _safe_read(store.load_latest_review_result, default=None)
    latest_id = latest_review.get("review_id") if isinstance(latest_review, dict) else None
    artifact_keys = _safe_read(lambda: store.list_artifacts(""), default=[])
    artifact_keys = artifact_keys if isinstance(artifact_keys, list) else []
    review_hashes: dict[str, str] = {}
    other_artifacts: dict[str, str] = {}
    for key in sorted(artifact_keys):
        if not isinstance(key, str):
            continue
        if key in _RESERVED_SNAPSHOT_KEYS or key.startswith(
            ("chapters/", "source/", ".", "glossary.db")
        ):
            continue
        if key.endswith((".lock", ".tmp")) or key.endswith(".jsonl"):
            continue
        if key.startswith("reviews/"):
            if key.endswith("/result.json"):
                value = _safe_read(lambda k=key: store.read_artifact(k), default=None)
                if isinstance(value, dict):
                    review_hashes[key] = canonical_digest(value)
            continue
        if key == "usage-pending.json":
            continue
        value = _safe_read(lambda k=key: store.read_artifact(k), default=None)
        if value is None or (isinstance(value, dict) and "__snapshot_error__" in value):
            continue
        other_artifacts[key] = canonical_digest(value)

    result_keys = sorted(review_hashes)
    latest_review_from_keys = None
    if result_keys:
        latest_key = result_keys[-1]
        value = _safe_read(lambda: store.read_artifact(latest_key), default=None)
        if isinstance(value, dict):
            latest_review_from_keys = value.get("review_id")

    return {
        "backend": backend,
        "exists": exists,
        "manifest": manifest,
        "chapters": chapters,
        "glossary": glossary,
        "usage": usage,
        "events": {
            "count": len(normalized_events),
            "sha256": canonical_digest(normalized_events),
        },
        "reviews": {
            "result_keys": result_keys,
            "result_hashes": review_hashes,
            "latest_review_id": latest_id,
            "latest_from_keys": latest_review_from_keys,
            "latest_sha256": canonical_digest(latest_review) if latest_review else None,
        },
        "artifacts": other_artifacts,
        "pending": _pending_flags(store),
    }


def snapshot_storage(store: Any, *, check_side_effects: bool = True) -> dict[str, Any]:
    """Read a state snapshot and detect files changed by the inspection itself."""
    run_dir = _run_dir(store)
    before = _state_signature(run_dir) if check_side_effects else {}
    snapshot = _collect_snapshot(store)
    # The side-effect guard covers the second pass for latest-review checks too.
    if check_side_effects:
        after = _state_signature(run_dir)
        side_effects = _signature_diff(before, after)
        snapshot["read_side_effects"] = {
            name: files for name, files in side_effects.items() if files
        }
    else:
        snapshot["read_side_effects"] = {}
    return snapshot


def _finding(category: str, code: str, scope: str, detail: str, **extra: Any) -> dict[str, Any]:
    return {"category": category, "code": code, "scope": scope, "detail": detail, **extra}


def check_state_integrity(
    store: Any, *, snapshot: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """Return findings from the snapshot's structural and cross-reference checks."""
    snap = snapshot if snapshot is not None else snapshot_storage(store)
    findings: list[dict[str, Any]] = []

    side_effects = snap.get("read_side_effects") or {}
    if any(side_effects.get(name) for name in ("added", "removed", "changed")):
        findings.append(
            _finding(
                "tool_caused",
                "snapshot_read_side_effect",
                "run_dir",
                "Reading state changed files; the inspection was not read-only",
                side_effects=side_effects,
            )
        )

    pending = snap.get("pending") or {}
    if pending.get("usage_pending"):
        findings.append(
            _finding(
                "uncommitted",
                "usage_commit_pending",
                "usage-pending.json",
                "A prepared usage journal has not been recovered/published",
            )
        )
    if pending.get("initializing"):
        findings.append(
            _finding(
                "uncommitted",
                "initialization_pending",
                "initializing",
                "Initialization marker exists without a completed initialization",
            )
        )

    manifest = snap.get("manifest") or {}
    if not manifest.get("present"):
        findings.append(
            _finding(
                "missing",
                "manifest_missing",
                "manifest",
                "No committed manifest was found",
                error=manifest.get("error"),
            )
        )
    else:
        source_sha = manifest.get("source_sha256")
        if not isinstance(source_sha, str) or re.fullmatch(r"[0-9a-f]{64}", source_sha) is None:
            findings.append(
                _finding(
                    "inconsistent",
                    "manifest_source_sha256_invalid",
                    "manifest.source_sha256",
                    "Manifest does not carry a 64-character lowercase SHA-256",
                )
            )
        entries = _safe_read(store.load_manifest, default={}).get("chapters", [])
        seen: set[int] = set()
        for position, entry in enumerate(entries if isinstance(entries, list) else []):
            if not isinstance(entry, dict):
                findings.append(
                    _finding(
                        "inconsistent",
                        "manifest_chapter_entry_invalid",
                        f"manifest.chapters[{position}]",
                        "Chapter entry is not an object",
                    )
                )
                continue
            index = entry.get("index")
            if not isinstance(index, int) or isinstance(index, bool):
                findings.append(
                    _finding(
                        "inconsistent",
                        "manifest_chapter_index_invalid",
                        f"manifest.chapters[{position}].index",
                        "Chapter index is not an integer",
                    )
                )
                continue
            if index in seen:
                findings.append(
                    _finding(
                        "inconsistent",
                        "manifest_duplicate_chapter_index",
                        f"manifest.chapters[{position}]",
                        f"Chapter index {index} appears more than once",
                    )
                )
                continue
            seen.add(index)
            chapter = (snap.get("chapters") or {}).get(str(index), {})
            if chapter.get("missing") or chapter.get("error"):
                category = "missing" if chapter.get("missing") else "inconsistent"
                findings.append(
                    _finding(
                        category,
                        "chapter_unreadable" if chapter.get("error") else "chapter_missing",
                        f"chapters/ch{index}.json",
                        chapter.get("error") or "Manifest chapter body is absent",
                    )
                )
                continue
            if chapter.get("index") != index:
                findings.append(
                    _finding(
                        "inconsistent",
                        "chapter_index_mismatch",
                        f"chapters/ch{index}.json",
                        f"Body index {chapter.get('index')!r} differs from manifest {index}",
                    )
                )

    # Orphan chapter bodies are state written without a manifest entry (uncommitted).
    keys = _safe_read(lambda: store.list_artifacts(""), default=[])
    manifest_entries = _safe_read(store.load_manifest, default={}).get("chapters", [])
    manifest_indices = {
        entry.get("index")
        for entry in manifest_entries
        if isinstance(entry, dict) and isinstance(entry.get("index"), int)
    }
    if isinstance(keys, list):
        for key in keys:
            match = re.fullmatch(r"chapters/ch(0|[1-9][0-9]*)\.json", str(key))
            if match and int(match.group(1)) not in manifest_indices:
                findings.append(
                    _finding(
                        "uncommitted",
                        "orphan_chapter_artifact",
                        str(key),
                        "Chapter body exists without a committed manifest entry",
                    )
                )

    glossary = snap.get("glossary") or {}
    stats = glossary.get("stats")
    terms = glossary.get("terms") if isinstance(glossary.get("terms"), dict) else {}
    if isinstance(stats, dict) and "terms" in stats:
        if stats.get("terms") != len(terms):
            findings.append(
                _finding(
                    "inconsistent",
                    "glossary_term_count_mismatch",
                    "glossary",
                    f"stats.terms={stats.get('terms')} but {len(terms)} terms were read",
                )
            )
        if glossary.get("open_conflicts") is not None and stats.get(
            "open_conflicts"
        ) != glossary.get("open_conflicts"):
            findings.append(
                _finding(
                    "inconsistent",
                    "glossary_conflict_count_mismatch",
                    "glossary",
                    "stats.open_conflicts differs from open_conflicts() result",
                    stats=stats.get("open_conflicts"),
                    observed=glossary.get("open_conflicts"),
                )
            )
    elif isinstance(stats, dict) and "__snapshot_error__" in stats:
        findings.append(
            _finding(
                "inconsistent",
                "glossary_stats_unreadable",
                "glossary",
                stats["__snapshot_error__"],
            )
        )

    usage = snap.get("usage") or {}
    if usage.get("present"):
        raw_usage = _safe_read(store.load_usage, default=None)
        try:
            validate_usage(raw_usage)
        except Exception as error:  # noqa: BLE001 - invalid ledgers are findings
            findings.append(
                _finding(
                    "inconsistent",
                    "usage_ledger_invalid",
                    "usage.json",
                    f"{type(error).__name__}: {error}",
                )
            )

    # Event payload integrity and batch-glossary checkpoint agreement.
    events = _safe_read(lambda: store.list_events(limit=0), default=[])
    expected_checkpoints: dict[int, set[str]] = {}
    if isinstance(events, list):
        for row in events:
            if not isinstance(row, dict):
                findings.append(
                    _finding("inconsistent", "event_row_invalid", "events.jsonl", "Non-object row")
                )
                continue
            if not isinstance(row.get("event"), str) or not isinstance(row.get("ts"), str):
                findings.append(
                    _finding(
                        "inconsistent",
                        "event_fields_missing",
                        "events.jsonl",
                        "Event row lacks string event/ts fields",
                    )
                )
            if row.get("event") != "batch_glossary_extracted":
                continue
            chapter = row.get("chapter")
            start = row.get("start_index")
            count = row.get("count")
            if (
                isinstance(chapter, int)
                and not isinstance(chapter, bool)
                and isinstance(start, int)
                and not isinstance(start, bool)
                and isinstance(count, int)
                and not isinstance(count, bool)
            ):
                expected_checkpoints.setdefault(chapter, set()).add(f"{start}:{count}")
        for chapter, expected in sorted(expected_checkpoints.items()):
            observed = _safe_read(
                lambda ci=chapter: store.completed_batch_glossary_keys(ci), default=set()
            )
            if observed != expected:
                findings.append(
                    _finding(
                        "inconsistent",
                        "glossary_checkpoint_mismatch",
                        f"chapter {chapter}",
                        "completed_batch_glossary_keys disagrees with event log",
                        expected=sorted(expected),
                        observed=sorted(observed) if isinstance(observed, set) else observed,
                    )
                )

    reviews = snap.get("reviews") or {}
    if reviews.get("latest_review_id") != reviews.get("latest_from_keys"):
        findings.append(
            _finding(
                "inconsistent",
                "review_latest_mismatch",
                "reviews",
                "load_latest_review_result disagrees with the lexically latest result key",
                latest=reviews.get("latest_review_id"),
                latest_from_keys=reviews.get("latest_from_keys"),
            )
        )

    return findings


def summarize_findings(findings: list[dict[str, Any]]) -> dict[str, Any]:
    by_category = {category: 0 for category in CATEGORIES}
    by_code: dict[str, int] = {}
    for finding in findings:
        category = finding.get("category", "unknown")
        by_category[category] = by_category.get(category, 0) + 1
        code = finding.get("code", "unknown")
        by_code[code] = by_code.get(code, 0) + 1
    return {
        "total": len(findings),
        "by_category": by_category,
        "by_code": by_code,
        "clean": not findings,
    }


def _diff_add(diff: dict[str, list[dict[str, str]]], bucket: str, scope: str, detail: str) -> None:
    diff[bucket].append({"scope": scope, "detail": detail})


def diff_snapshots(
    before: dict[str, Any], after: dict[str, Any]
) -> dict[str, list[dict[str, str]]]:
    """Describe what changed between two snapshots by scope."""
    diff: dict[str, list[dict[str, str]]] = {
        "missing": [],
        "added": [],
        "changed": [],
        "pending": [],
    }
    if before.get("manifest", {}).get("present") and not after.get("manifest", {}).get("present"):
        _diff_add(diff, "missing", "manifest", "manifest was present before and is absent now")
    elif not before.get("manifest", {}).get("present") and after.get("manifest", {}).get("present"):
        _diff_add(diff, "added", "manifest", "manifest appeared")
    elif before.get("manifest", {}).get("sha256") != after.get("manifest", {}).get("sha256"):
        _diff_add(diff, "changed", "manifest", "manifest content hash changed")

    for section in ("chapters", "artifacts", "terms"):
        if section == "terms":
            old = before.get("glossary", {}).get("terms", {})
            new = after.get("glossary", {}).get("terms", {})
            prefix = "glossary.terms"
        elif section == "artifacts":
            old = before.get("artifacts", {})
            new = after.get("artifacts", {})
            prefix = "artifacts"
        else:
            old = before.get("chapters", {})
            new = after.get("chapters", {})
            prefix = "chapters"
        for key in sorted(set(old) - set(new)):
            _diff_add(diff, "missing", f"{prefix}.{key}", "item removed")
        for key in sorted(set(new) - set(old)):
            _diff_add(diff, "added", f"{prefix}.{key}", "item added")
        for key in sorted(set(old) & set(new)):
            if section == "artifacts":
                old_value, new_value = old[key], new[key]
            elif section == "chapters":
                if not old[key].get("missing") and new[key].get("missing"):
                    _diff_add(diff, "missing", f"{prefix}.{key}", "chapter body removed")
                    continue
                if old[key].get("missing") and not new[key].get("missing"):
                    _diff_add(diff, "added", f"{prefix}.{key}", "chapter body restored")
                    continue
                old_value = canonical_digest(old[key])
                new_value = canonical_digest(new[key])
            else:
                old_value = canonical_digest(old[key])
                new_value = canonical_digest(new[key])
            if old_value != new_value:
                _diff_add(diff, "changed", f"{prefix}.{key}", "content changed")

    for section in ("usage", "events", "reviews"):
        old_sha = canonical_digest(
            {k: v for k, v in before.get(section, {}).items() if k != "latest_from_keys"}
        )
        new_sha = canonical_digest(
            {k: v for k, v in after.get(section, {}).items() if k != "latest_from_keys"}
        )
        if old_sha != new_sha:
            _diff_add(diff, "changed", section, f"{section} summary changed")

    old_pending = before.get("pending", {})
    new_pending = after.get("pending", {})
    for key in sorted(new_pending):
        if new_pending.get(key) and not old_pending.get(key):
            _diff_add(diff, "pending", f"pending.{key}", "pending marker appeared")
        elif old_pending.get(key) and not new_pending.get(key):
            _diff_add(diff, "missing", f"pending.{key}", "pending marker disappeared")
    return diff


def classify_diff(diff: dict[str, list[dict[str, str]]]) -> list[dict[str, Any]]:
    """Map a raw snapshot diff onto the Stage 5 integrity categories."""
    findings: list[dict[str, Any]] = []
    for item in diff.get("missing", []):
        findings.append(_finding("missing", "snapshot_item_missing", item["scope"], item["detail"]))
    for item in diff.get("added", []):
        findings.append(
            _finding("uncommitted", "snapshot_item_added", item["scope"], item["detail"])
        )
    for item in diff.get("pending", []):
        findings.append(
            _finding("uncommitted", "snapshot_pending_marker", item["scope"], item["detail"])
        )
    for item in diff.get("changed", []):
        findings.append(_finding("changed", "snapshot_item_changed", item["scope"], item["detail"]))
    return findings


def compare_snapshots(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Return raw diff, classified findings and summary counts."""
    diff = diff_snapshots(before, after)
    findings = classify_diff(diff)
    return {"diff": diff, "findings": findings, "summary": summarize_findings(findings)}


def sqlite_fingerprint(database_path: str | Path) -> dict[str, Any]:
    """Read-only table counts, schema checks and checksums for one quiescent database."""
    path = Path(database_path).resolve()
    started = time.perf_counter()
    fingerprint: dict[str, Any] = {
        "path_name": path.name,
        "bytes": path.stat().st_size,
        "sha256": file_sha256(path),
    }
    sidecars = {}
    for suffix in ("-wal", "-shm"):
        sidecar = Path(str(path) + suffix)
        if sidecar.exists():
            sidecars[suffix] = {"bytes": sidecar.stat().st_size, "sha256": file_sha256(sidecar)}
    fingerprint["sidecars"] = sidecars
    uri = path.as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        connection.row_factory = sqlite3.Row
        fingerprint["quick_check"] = connection.execute("PRAGMA quick_check").fetchone()[0]
        fingerprint["user_version"] = connection.execute("PRAGMA user_version").fetchone()[0]
        fingerprint["page_size"] = connection.execute("PRAGMA page_size").fetchone()[0]
        fingerprint["page_count"] = connection.execute("PRAGMA page_count").fetchone()[0]
        fingerprint["freelist_count"] = connection.execute("PRAGMA freelist_count").fetchone()[0]
        fingerprint["journal_mode"] = connection.execute("PRAGMA journal_mode").fetchone()[0]
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            )
        ]
        counts: dict[str, int] = {}
        for table in tables:
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
                counts[table] = connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        fingerprint["tables"] = counts
        fingerprint["indexes"] = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL ORDER BY name"
            )
        ]
    finally:
        connection.close()
    fingerprint["elapsed_ms"] = round((time.perf_counter() - started) * 1000.0, 3)
    return fingerprint


def storage_fingerprint(store: Any) -> dict[str, Any]:
    """Backend-specific on-disk fingerprint of the run directory."""
    backend = backend_name(store)
    run_dir = Path(_run_dir(store))
    if backend == "sqlite":
        database = run_dir / "state.sqlite3"
        if not database.exists():
            return {"backend": "sqlite", "state_present": False, "files": []}
        return {
            "backend": "sqlite",
            "state_present": True,
            "database": sqlite_fingerprint(database),
        }
    files = []
    total = 0
    if run_dir.is_dir():
        for path in sorted(run_dir.rglob("*")):
            if not path.is_file():
                continue
            size = path.stat().st_size
            total += size
            entry: dict[str, Any] = {
                "path": path.relative_to(run_dir).as_posix(),
                "bytes": size,
            }
            try:
                entry["sha256"] = file_sha256(path)
            except PermissionError:
                # Windows keeps an exclusive handle on the active run lock / open WAL.
                entry["sha256"] = None
                entry["open_handle"] = True
            files.append(entry)
    return {"backend": "file", "state_present": bool(files), "files": files, "bytes": total}


def full_integrity_report(store: Any, *, include_fingerprint: bool = True) -> dict[str, Any]:
    """Snapshot, structural checks and optional on-disk fingerprint in one report."""
    snapshot = snapshot_storage(store)
    findings = check_state_integrity(store, snapshot=snapshot)
    return {
        "backend": backend_name(store),
        "snapshot": snapshot,
        "findings": findings,
        "summary": summarize_findings(findings),
        "fingerprint": storage_fingerprint(store) if include_fingerprint else None,
    }


def verify_original_manifest(
    root: str | Path,
    manifest_path: str | Path,
    *,
    check_extra: bool = True,
) -> dict[str, Any]:
    """Re-hash original sample files against a manifest without writing to the sample tree."""
    started = time.perf_counter()
    root_path = Path(root)
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    entries = manifest.get("files", [])
    missing: list[str] = []
    size_mismatch: list[str] = []
    hash_mismatch: list[str] = []
    checked_bytes = 0
    expected_rel: set[str] = set()
    for entry in entries:
        rel = entry["rel"]
        expected_rel.add(rel)
        path = root_path / rel
        if not path.is_file():
            missing.append(rel)
            continue
        size = path.stat().st_size
        checked_bytes += size
        if size != entry.get("bytes"):
            size_mismatch.append(rel)
            continue
        if file_sha256(path) != entry.get("sha256"):
            hash_mismatch.append(rel)
    extra_files: list[str] = []
    if check_extra and root_path.is_dir():
        for directory, _dirs, files in os.walk(root_path):
            for name in files:
                rel = Path(directory, name).relative_to(root_path).as_posix()
                if rel not in expected_rel:
                    extra_files.append(rel)
        extra_files.sort()
    unchanged = not (missing or size_mismatch or hash_mismatch or (check_extra and extra_files))
    return {
        "root_name": root_path.name,
        "manifest_file_count": len(entries),
        "manifest_total_bytes": manifest.get("total_bytes"),
        "checked_files": len(entries) - len(missing),
        "matched_files": len(entries) - len(missing) - len(size_mismatch) - len(hash_mismatch),
        "checked_bytes": checked_bytes,
        "missing": missing,
        "size_mismatch": size_mismatch,
        "hash_mismatch": hash_mismatch,
        "extra_files": extra_files,
        "check_extra": check_extra,
        "unchanged": unchanged,
        "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 3),
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stage 5 integrity helpers")
    subparsers = parser.add_subparsers(dest="command", required=True)
    verify = subparsers.add_parser("verify-manifest", help="Re-hash a tree against a manifest")
    verify.add_argument("--root", required=True)
    verify.add_argument("--manifest", required=True)
    verify.add_argument("--out")
    verify.add_argument("--no-extra", action="store_true")
    fingerprint = subparsers.add_parser("fingerprint-sqlite", help="Read-only database fingerprint")
    fingerprint.add_argument("path")
    fingerprint.add_argument("--out")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.command == "verify-manifest":
        result = verify_original_manifest(args.root, args.manifest, check_extra=not args.no_extra)
    else:
        result = sqlite_fingerprint(args.path)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":  # pragma: no cover - lab runner entry
    raise SystemExit(main())
