"""Model-free EPUB source parsing and validated source artifacts.

Callers own the book run lock while parsing or publishing artifacts. A parsed
document is not an initialized translation and never changes derived state.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from wenyi_core import book_title
from wenyi_core.config import Config
from wenyi_core.events import ProgressFn
from wenyi_core.files.source_hash import source_sha256
from wenyi_core.formats.ingest.segmenter import load_document
from wenyi_core.models import Document
from wenyi_core.models.document import OBJECT_SCHEMA_VERSION, uses_epub_template
from wenyi_core.storage import Storage
from wenyi_core.storage.run_store import resolve_file_run_dir


def ingest_config(config: Config) -> dict[str, Any]:
    """Fingerprint the parsing inputs shared by preview and initialization."""
    return {
        "source_lang": config.source_lang,
        "target_lang": config.target_lang,
        "max_tokens_per_segment": config.segment.max_tokens_per_segment,
    }


def load_parsed_document(
    storage: Storage, input_path: str, config: Config, *, actual_sha256: str | None = None
) -> Document | None:
    """Return source chapters only when their content and parsing settings match."""
    cached = storage.read_artifact("parsed_document.json")
    if not isinstance(cached, dict):
        return None
    digest = actual_sha256 or source_sha256(input_path)
    if cached.get("source_sha256") != digest or cached.get("ingest_config") != ingest_config(
        config
    ):
        return None
    document = Document.model_validate(cached["document"])
    if (
        uses_epub_template(document.fmt, document.meta)
        and document.meta.get("epub_objects") != OBJECT_SCHEMA_VERSION
    ):
        return None
    document.source_path = input_path
    return document


def require_resumable(storage: Storage) -> None:
    """Refuse saved EPUB state that this version cannot continue; caller holds the lock."""
    manifest = storage.load_manifest()
    meta = manifest.get("meta") or {}
    if not uses_epub_template(manifest.get("fmt"), meta):
        raise ValueError("Only EPUB projects are supported; re-import the book as a new project.")
    if meta.get("epub_objects") != OBJECT_SCHEMA_VERSION:
        raise ValueError(
            "This project was saved before protected-object metadata was introduced. "
            "Re-import the EPUB as a new project."
        )


def parse_document(
    storage: Storage,
    input_path: str,
    config: Config,
    *,
    expected_sha256: str | None = None,
    progress: ProgressFn | None = None,
) -> Document:
    """Parse or reuse EPUB chapters; the caller holds the book run lock."""
    digest = source_sha256(input_path)
    if expected_sha256 is not None and digest != expected_sha256:
        raise ValueError("Source changed during parsing; ensure the file is stable and retry.")
    if storage.exists():
        storage.ensure_source_identity(input_path, actual_sha256=digest)
        manifest = storage.load_manifest()
        if not uses_epub_template(manifest.get("fmt"), manifest.get("meta") or {}):
            raise ValueError("Only EPUB projects are supported.")
    cached = load_parsed_document(storage, input_path, config, actual_sha256=digest)
    if cached is not None:
        document = cached
    else:
        if progress:
            progress(0, 0, "progress.stage.parsing")
        document = load_document(
            input_path,
            config.source_lang,
            config.target_lang,
            split_segments=config.segment.max_tokens_per_segment,
        )
    if source_sha256(input_path) != digest:
        raise ValueError("Source changed during parsing; ensure the file is stable and retry.")
    if cached is None:
        storage.write_artifact(
            "parsed_document.json",
            {
                "source_sha256": digest,
                "ingest_config": ingest_config(config),
                "document": document.model_dump(mode="json"),
            },
        )
    return document


def locate_input_storage(
    input_path: str,
    config: Config,
    storage_factory: Callable[[str], Storage],
    *,
    progress: ProgressFn | None = None,
) -> tuple[Storage, str]:
    """Resolve local state before constructing a store that may create directories."""
    run_dir, digest = locate_input_run(input_path, config, progress=progress)
    return storage_factory(run_dir), digest


def locate_input_run(
    input_path: str, config: Config, *, progress: ProgressFn | None = None
) -> tuple[str, str]:
    """Locate EPUB state using the filename or metadata title, without parsing chapters."""
    if progress:
        progress(0, 0, "progress.stage.locateSource")
    digest = source_sha256(input_path)
    title = book_title(input_path)
    if source_sha256(input_path) != digest:
        raise ValueError("Source changed during parsing; ensure the file is stable and retry.")
    run_dir = resolve_file_run_dir(
        config.state_dir,
        title,
        config.target_lang,
        source_lang=config.source_lang,
        actual_sha256=digest,
    )
    return run_dir, digest
