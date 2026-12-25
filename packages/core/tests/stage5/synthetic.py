"""Deterministic, fictional synthetic project/state generator for Stage 5 tests.

Every string is generated from a fixed vocabulary and random seed; no real book text is
used and no network or native EPUB dependency is involved. The generator writes through
the public storage interface so FileStorage and SqliteStorage receive the same logical
content. Reports record parameters, version, counts, timings, footprint and integrity
findings; generated data belongs in the external lab directory, never in the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from wenyi_core.llm.usage import UsageSample, UsageTracker
from wenyi_core.models.document import Chapter, Document, Segment
from wenyi_core.models.glossary import GlossaryTerm
from wenyi_core.storage.file import FileStorage
from wenyi_core.storage.sqlite import SqliteStorage

GENERATOR_VERSION = "stage5-synthetic-1"
BACKENDS = ("sqlite", "file")

# Artificial syllables, not words from any language or book.
_SOURCE_WORDS = (
    "amber",
    "birch",
    "cinder",
    "dapple",
    "ember",
    "fable",
    "glimmer",
    "harbor",
    "ivory",
    "juniper",
    "kestrel",
    "lantern",
    "meadow",
    "nimbus",
    "orchard",
    "pebble",
    "quill",
    "ripple",
    "saffron",
    "thistle",
    "umber",
    "willow",
    "yarrow",
    "zephyr",
)
_TARGET_SYLLABLES = (
    "lo",
    "mi",
    "ta",
    "sen",
    "ri",
    "ka",
    "vo",
    "dun",
    "sha",
    "pel",
    "nor",
    "qui",
    "fen",
    "bra",
    "tis",
    "wen",
)


@dataclass(frozen=True)
class SyntheticParams:
    """Parameters that completely describe one synthetic project."""

    name: str
    chapters: int
    segments_per_chapter: int
    seed: int = 20261225
    term_count: int = 20
    conflict_count: int = 5
    resolved_conflicts: int = 2
    events_per_chapter: int = 2
    review_runs: int = 2
    review_artifacts_per_run: int = 2
    source_lang: str = "en"
    target_lang: str = "zh"
    fmt: str = "text"

    def __post_init__(self) -> None:
        if not self.name or not all(c.isalnum() or c in "_-" for c in self.name):
            raise ValueError("Synthetic name must be a portable identifier")
        if self.chapters < 1 or self.segments_per_chapter < 1:
            raise ValueError("Synthetic chapters and segments must be positive")
        if self.term_count < 0 or self.conflict_count < 0:
            raise ValueError("Synthetic term/conflict counts must be non-negative")
        if self.conflict_count > self.term_count:
            raise ValueError("Synthetic conflicts cannot exceed terms")
        if not 0 <= self.resolved_conflicts <= self.conflict_count:
            raise ValueError("resolved_conflicts must be within conflict_count")
        if self.events_per_chapter < 1:
            raise ValueError("events_per_chapter must be at least 1")
        if self.review_runs < 0 or self.review_artifacts_per_run < 0:
            raise ValueError("Synthetic review counts must be non-negative")
        if self.review_runs > 999:
            raise ValueError("Synthetic review runs must fit the three-digit identifier")

    @property
    def total_segments(self) -> int:
        return self.chapters * self.segments_per_chapter

    @property
    def expected_event_count(self) -> int:
        return 2 + self.chapters * self.events_per_chapter


PROFILES: dict[str, SyntheticParams] = {
    "small": SyntheticParams(
        name="small",
        chapters=10,
        segments_per_chapter=100,
        seed=20261225,
        term_count=20,
        conflict_count=6,
        resolved_conflicts=2,
        review_runs=2,
        review_artifacts_per_run=2,
    ),
    "medium": SyntheticParams(
        name="medium",
        chapters=100,
        segments_per_chapter=300,
        seed=20261226,
        term_count=60,
        conflict_count=15,
        resolved_conflicts=5,
        review_runs=3,
        review_artifacts_per_run=3,
    ),
    "large": SyntheticParams(
        name="large",
        chapters=50,
        segments_per_chapter=500,
        seed=20261227,
        term_count=80,
        conflict_count=20,
        resolved_conflicts=6,
        review_runs=3,
        review_artifacts_per_run=3,
    ),
}


def make_storage(backend: str, run_dir: str | Path, *, create: bool = True):
    """Construct one supported local backend without any optional service."""
    if backend == "file":
        return FileStorage(str(run_dir), create=create)
    if backend == "sqlite":
        return SqliteStorage(str(run_dir), create=create)
    raise ValueError(f"Unsupported synthetic backend: {backend!r}")


def close_storage(store, backend: str) -> None:
    """Release backend-specific connections."""
    if backend == "sqlite":
        store.close_all()
    else:
        store.close()


def _target_sentence(rng: random.Random, length: int) -> str:
    return "".join(rng.choice(_TARGET_SYLLABLES) for _ in range(length))


def build_document(params: SyntheticParams, source_path: str) -> tuple[Document, str]:
    """Return a deterministic Document and the synthetic source file text."""
    rng = random.Random(params.seed)
    chapters: list[Chapter] = []
    source_lines: list[str] = []
    for ci in range(params.chapters):
        segments: list[Segment] = []
        for si in range(params.segments_per_chapter):
            word_count = 6 + rng.randrange(6)
            words = " ".join(rng.choice(_SOURCE_WORDS) for _ in range(word_count))
            source = f"S{ci:03d}P{si:04d} {words}"
            target = f"T{ci:03d}P{si:04d} {_target_sentence(rng, 4 + word_count)}"
            segments.append(
                Segment(
                    index=si,
                    source=source,
                    target=target,
                    anchor=f"synthetic-anchor-{ci}-{si}",
                )
            )
            source_lines.append(source)
        digest_input = "\n".join(segment.source for segment in segments).encode("utf-8")
        chapter_digest = hashlib.sha256(digest_input).hexdigest()
        chapters.append(
            Chapter(
                index=ci,
                title=f"Synthetic Chapter {ci + 1:04d}",
                href=f"synthetic/ch{ci + 1:04d}.xhtml",
                meta={"source_digest": chapter_digest, "synthetic": True},
                segments=segments,
            )
        )
    document = Document(
        title=f"Synthetic Book {params.name} seed={params.seed}",
        source_lang=params.source_lang,
        target_lang=params.target_lang,
        fmt=params.fmt,
        source_path=source_path,
        meta={"synthetic": True, "generator": GENERATOR_VERSION, "seed": params.seed},
        chapters=chapters,
    )
    return document, "\n".join(source_lines) + "\n"


def content_sha256(document: Document) -> str:
    """Hash logical content while excluding host paths and file-system metadata."""
    payload = {
        "title": document.title,
        "source_lang": document.source_lang,
        "target_lang": document.target_lang,
        "fmt": document.fmt,
        "meta": document.meta,
        "chapters": [
            {
                "index": chapter.index,
                "title": chapter.title,
                "href": chapter.href,
                "meta": chapter.meta,
                "segments": [
                    segment.model_dump(include={"index", "source", "target", "kind", "anchor"})
                    for segment in chapter.segments
                ],
            }
            for chapter in document.chapters
        ],
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _terms(params: SyntheticParams) -> list[GlossaryTerm]:
    terms: list[GlossaryTerm] = []
    for index in range(params.term_count):
        terms.append(
            GlossaryTerm(
                source=f"SyntheticTerm{index:04d}",
                target=f"SynthTarget{index:04d}",
                reading=f"reading{index:04d}",
                type="person" if index % 2 == 0 else "term",
                gender="female" if index % 2 == 0 else "",
                aliases=[f"SynthAlias{index:04d}"],
                note="synthetic",
            )
        )
    return terms


def footprint(run_dir: str | Path) -> dict[str, Any]:
    """Summarize files under a generated run directory without reading real data."""
    root = Path(run_dir)
    files: list[dict[str, Any]] = []
    total = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        size = path.stat().st_size
        total += size
        files.append({"path": path.relative_to(root).as_posix(), "bytes": size})
    return {
        "files": len(files),
        "bytes": total,
        "non_lock_files": sum(1 for f in files if not f["path"].endswith(".lock")),
        "largest": max(files, key=lambda item: item["bytes"]) if files else None,
    }


def generate_project(
    params: SyntheticParams,
    root_dir: str | Path,
    *,
    backend: str = "sqlite",
) -> dict[str, Any]:
    """Generate one complete synthetic project in a new/empty directory.

    Returns a JSON-serializable report. The target directory must not already contain
    entries so a previous run can never be mistaken for this generation.
    """
    from tests.stage5.integrity import full_integrity_report

    if backend not in BACKENDS:
        raise ValueError(f"Unsupported synthetic backend: {backend!r}")
    root = Path(root_dir)
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"Synthetic target directory is not empty: {root}")
    root.mkdir(parents=True, exist_ok=True)
    run_dir = root / "run"
    source_path = root / "source.txt"
    started = time.perf_counter()

    doc_started = time.perf_counter()
    document, source_text = build_document(params, str(source_path))
    doc_sha = content_sha256(document)
    source_path.write_text(source_text, encoding="utf-8")
    doc_ms = (time.perf_counter() - doc_started) * 1000.0

    source_digest = hashlib.sha256(source_path.read_bytes()).hexdigest()
    store = make_storage(backend, run_dir)
    counts: dict[str, Any] = {
        "chapters": params.chapters,
        "segments": params.total_segments,
        "segments_with_target": params.total_segments,
    }
    upsert_counts = {"inserted": 0, "conflict": 0, "unchanged": 0}
    resolved = 0
    timings: dict[str, float] = {"document_ms": round(doc_ms, 3)}
    try:
        with store.lock():
            init_started = time.perf_counter()
            store.begin_initialization(source_digest)
            manifest = store.init_from_document(document)
            for entry in manifest["chapters"]:
                entry["status"] = "done"
            store.save_manifest(manifest)
            store.ensure_source_identity(str(source_path), actual_sha256=source_digest)
            timings["init_save_ms"] = round((time.perf_counter() - init_started) * 1000.0, 3)

            glossary_started = time.perf_counter()
            terms = _terms(params)
            for term in terms:
                result = store.upsert_term(term, chapter=0)
                upsert_counts[result] = upsert_counts.get(result, 0) + 1
            for index in range(params.conflict_count):
                source = terms[index].source
                result = store.upsert_term(
                    GlossaryTerm(
                        source=source,
                        target=f"SynthAlt{index:04d}",
                        type=terms[index].type,
                    ),
                    chapter=params.chapters - 1,
                )
                upsert_counts[result] = upsert_counts.get(result, 0) + 1
            for index in range(params.resolved_conflicts):
                source = terms[index].source
                if store.resolve_term(source, f"SynthFinal{index:04d}"):
                    resolved += 1
                store.mark_conflicts_resolved(source)
            timings["glossary_ms"] = round((time.perf_counter() - glossary_started) * 1000.0, 3)

            events_started = time.perf_counter()
            store.log_event("synthetic_run_started", seed=params.seed, chapters=params.chapters)
            for ci in range(params.chapters):
                store.log_event(
                    "batch_glossary_extracted",
                    chapter=ci,
                    start_index=0,
                    count=params.segments_per_chapter,
                    summary={
                        "inserted": 0,
                        "conflict": 0,
                        "unchanged": 0,
                        "history_matched": 0,
                        "history_aligned": 0,
                        "history_unresolved": 0,
                    },
                )
                for step in range(1, params.events_per_chapter):
                    store.log_event(
                        "synthetic_progress",
                        chapter=ci,
                        step=step,
                        segments=params.segments_per_chapter,
                    )
            store.log_event("synthetic_run_finished", seed=params.seed)
            timings["events_ms"] = round((time.perf_counter() - events_started) * 1000.0, 3)

            usage_started = time.perf_counter()
            tracker = UsageTracker()
            for _ in range(params.chapters):
                tracker.record(
                    "cheap",
                    UsageSample(prompt_tokens=10, completion_tokens=5, total_tokens=15),
                    "synthetic.translate",
                )
            usage = tracker.summary()
            store.save_usage(usage)
            store.save_analysis(
                {
                    "synopsis": f"Synthetic analysis for {params.name} seed={params.seed}.",
                    "synthetic": True,
                }
            )
            timings["usage_analysis_ms"] = round((time.perf_counter() - usage_started) * 1000.0, 3)

            review_started = time.perf_counter()
            review_ids: list[str] = []
            for run_index in range(1, params.review_runs + 1):
                review_id = f"review-synthetic-{run_index:03d}"
                review_ids.append(review_id)
                prefix = f"reviews/{review_id}"
                store.write_artifact(
                    f"{prefix}/result.json",
                    {
                        "review_id": review_id,
                        "outcome": "completed",
                        "summary": {"synthetic_issues": run_index - 1, "chapters": params.chapters},
                        "synthetic": True,
                    },
                )
                store.write_artifact(f"{prefix}/usage.json", usage)
                for artifact_index in range(params.review_artifacts_per_run):
                    store.write_artifact(
                        f"{prefix}/rounds/1/initial/ch{artifact_index:04d}.json",
                        {
                            "review_id": review_id,
                            "chunk": artifact_index,
                            "issues": [],
                            "synthetic": True,
                            "source_chars": params.segments_per_chapter * 10,
                        },
                    )
                store.append_artifact_record(
                    f"{prefix}/events.jsonl",
                    {"event": "review_started", "review_id": review_id, "synthetic": True},
                )
                store.append_artifact_record(
                    f"{prefix}/events.jsonl",
                    {"event": "review_finished", "review_id": review_id, "synthetic": True},
                )
            timings["reviews_ms"] = round((time.perf_counter() - review_started) * 1000.0, 3)

            # Read back through public storage methods and compare with parameters.
            loaded_manifest = store.load_manifest()
            assert loaded_manifest["source_sha256"] == source_digest
            assert len(loaded_manifest["chapters"]) == params.chapters
            assert all(entry["status"] == "done" for entry in loaded_manifest["chapters"])
            assert store.pending_chapters() == []
            glossary_stats = store.stats()
            assert glossary_stats == {
                "terms": params.term_count,
                "open_conflicts": params.conflict_count - params.resolved_conflicts,
            }, glossary_stats
            latest_review = store.load_latest_review_result()
            expected_latest = review_ids[-1] if review_ids else None
            assert (latest_review or {}).get("review_id") == expected_latest
            event_count = len(store.list_events(limit=0))
            assert event_count == params.expected_event_count, event_count
            completed = store.completed_batch_glossary_keys(0)
            assert completed == {f"0:{params.segments_per_chapter}"}, completed

            integrity = full_integrity_report(store)
            if integrity["findings"]:
                raise AssertionError(f"Synthetic generation failed integrity: {integrity}")
        timings["total_before_close_ms"] = round((time.perf_counter() - started) * 1000.0, 3)
    finally:
        close_storage(store, backend)

    timings["total_ms"] = round((time.perf_counter() - started) * 1000.0, 3)
    report: dict[str, Any] = {
        "generator_version": GENERATOR_VERSION,
        "backend": backend,
        "params": asdict(params),
        "content_sha256": doc_sha,
        "source_sha256": source_digest,
        "state_dir": str(run_dir),
        "counts": {
            **counts,
            "terms_inserted": upsert_counts.get("inserted", 0),
            "conflicts": upsert_counts.get("conflict", 0),
            "resolved_conflicts": resolved,
            "open_conflicts": glossary_stats["open_conflicts"],
            "events": event_count,
            "review_runs": params.review_runs,
            "review_artifacts": (params.review_runs * (2 + params.review_artifacts_per_run)),
            "usage_calls": usage["totals"]["calls"],
            "usage_total_tokens": usage["totals"]["total_tokens"],
        },
        "timings_ms": timings,
        "footprint": footprint(root),
        "integrity": {
            "findings": integrity["findings"],
            "summary": integrity["summary"],
            "fingerprint": integrity["fingerprint"],
        },
    }
    return report


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=[*sorted(PROFILES), "custom"], default="small")
    parser.add_argument("--name")
    parser.add_argument("--chapters", type=int)
    parser.add_argument("--segments-per-chapter", type=int)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--terms", type=int)
    parser.add_argument("--conflicts", type=int)
    parser.add_argument("--resolved-conflicts", type=int)
    parser.add_argument("--events-per-chapter", type=int)
    parser.add_argument("--review-runs", type=int)
    parser.add_argument("--review-artifacts-per-run", type=int)
    parser.add_argument("--backend", choices=BACKENDS, default="sqlite")
    parser.add_argument("--out", required=True, help="Lab output directory for data and report")
    parser.add_argument("--replace", action="store_true", help="Replace target directory")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.profile == "custom":
        if args.name is None or args.chapters is None or args.segments_per_chapter is None:
            raise SystemExit("--profile custom requires --name, --chapters, --segments-per-chapter")
        base = SyntheticParams(
            name=args.name,
            chapters=args.chapters,
            segments_per_chapter=args.segments_per_chapter,
        )
    else:
        base = PROFILES[args.profile]
        if args.name is not None:
            base = replace(base, name=args.name)
    overrides = {
        "chapters": args.chapters,
        "segments_per_chapter": args.segments_per_chapter,
        "seed": args.seed,
        "term_count": args.terms,
        "conflict_count": args.conflicts,
        "resolved_conflicts": args.resolved_conflicts,
        "events_per_chapter": args.events_per_chapter,
        "review_runs": args.review_runs,
        "review_artifacts_per_run": args.review_artifacts_per_run,
    }
    params = replace(base, **{key: value for key, value in overrides.items() if value is not None})

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{params.name}_{args.backend}"
    if target.exists():
        if not args.replace:
            raise SystemExit(f"Target exists (pass --replace to regenerate): {target}")
        shutil.rmtree(target)
    report = generate_project(params, target, backend=args.backend)
    report_path = out_dir / f"{params.name}_{args.backend}.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "report": report_path.name,
                "backend": report["backend"],
                "counts": report["counts"],
                "timings_ms": report["timings_ms"],
                "footprint": report["footprint"],
                "integrity_findings": len(report["integrity"]["findings"]),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":  # pragma: no cover - lab runner entry
    raise SystemExit(main())
