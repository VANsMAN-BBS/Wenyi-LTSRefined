"""Read and write EPUB documents as engine units.

The desktop product translates EPUB only. HTML, CSS, images, fonts, MathML and
annotation markup inside an EPUB remain part of the EPUB pipeline; other standalone
document formats are not supported.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from os import PathLike, fspath
from typing import TYPE_CHECKING, Any

from ..files.source_hash import source_sha256
from ..i18n.languages import require_target_language
from ..models.document import Document
from ..storage.run_store import ExportSnapshotStore
from ..text.richtext import RichText
from ..text.units import Unit
from .ingest.epub_reader import peek_epub_title
from .units import (
    _flat,
    _place,
    _plain,
    _rich,
    _titles,
    paragraph_units,
)

if TYPE_CHECKING:
    pass

_OUTPUT_FORMATS = {".epub": "epub"}


def read(
    path: str | PathLike[str],
    *,
    cache: str | PathLike[str] | None = None,
) -> list[Unit]:
    """Extract the translatable text units of an EPUB file.

    Notes, formulas and images become placeholders; links and character styles
    become spans. Each chapter is one ``group``, headings have the role
    ``title``, and book/document titles follow in the group ``titles``.
    """
    del cache  # EPUB parsing is local; kept for API compatibility with callers.
    document = _load(fspath(path), "auto", "zh")
    registry = document.meta.get("epub_annotation_contexts")
    units = [unit for unit, _ in paragraph_units(document.chapters, registry)]
    headings = {_flat(_plain(unit.text)) for unit in units if unit.role == "title"}
    units += [
        Unit(title, {"title": title}, group="titles", role="title")
        for title in dict.fromkeys(_titles(document))
        if title not in headings
    ]
    return units


def write(
    units: Iterable[Unit],
    destination: str | PathLike[str],
    *,
    original: str | PathLike[str],
    target: str,
    source: str = "auto",
    bilingual: bool = False,
    source_first: bool = False,
    cache: str | PathLike[str] | None = None,
) -> None:
    """Write ``units`` into an EPUB copy of ``original``.

    Only ``.epub`` destinations are supported. The original EPUB layout, resources
    and navigation are reused and translated units are placed back into it.
    """
    del cache
    out, path = fspath(destination), fspath(original)
    extension = os.path.splitext(out)[1].lower()
    if extension not in _OUTPUT_FORMATS:
        raise ValueError(f"Cannot write {extension or 'a file without extension'}: use .epub")
    if bilingual and source == "auto":
        raise ValueError("Bilingual output labels the original text; pass source, such as 'en'")
    target = require_target_language(target)
    units = list(units)
    run_dir = os.path.dirname(os.path.abspath(out))

    def publish(document: Document) -> None:
        from .assemble.writer import assemble

        titles = _fill(document, units)
        store = ExportSnapshotStore.from_parsed_document(run_dir, document, source_sha256(path))
        manifest = store.load_manifest()
        _fill_titles(manifest, titles)
        assemble(
            ExportSnapshotStore(
                run_dir, manifest, {chapter.index: chapter for chapter in document.chapters}
            ),
            path,
            out,
            "epub",
            bilingual=bilingual,
            order="source_first" if source_first else "target_first",
            about_page=False,
        )

    document = _load(path, source, target)
    publish(document)


def book_title(path: str | PathLike[str]) -> str:
    """Return the title of an EPUB without reading its chapters."""
    name = fspath(path)
    extension = os.path.splitext(name)[1].lower()
    if extension == ".epub":
        return peek_epub_title(name)
    raise ValueError(f"Unsupported format: {extension} (supported: .epub)")


def _load(path: str, source: str, target: str) -> Document:
    from .ingest.segmenter import load_document

    return load_document(path, source, target)


def _paragraphs(document: Document) -> list[tuple[int, int, RichText]]:
    """Return what decides whether units of one parse fit into another."""
    return [
        (chapter.index, segment.index, _rich(segment, None))
        for chapter in document.chapters
        for segment in chapter.text_segments
    ]


def _fill(document: Document, units: Iterable[Unit]) -> dict[str, str]:
    """Store translations in the parsed document and return the translated titles."""
    registry = document.meta.get("epub_annotation_contexts")
    segments = {
        (chapter.index, segment.index): (segment, _rich(segment, registry))
        for chapter in document.chapters
        for segment in chapter.text_segments
    }
    headings: dict[str, str] = {}
    titles: dict[str, str] = {}
    for unit in units:
        meta = unit.meta if isinstance(unit.meta, dict) else {}
        if "title" in meta:
            if unit.target is not None:
                titles[_flat(meta["title"])] = _plain(unit.target)
            continue
        position: Any = (meta.get("chapter"), meta.get("segment"))
        segment, source = segments.get(position, (None, None))
        if segment is None or source != unit.text:
            raise ValueError(
                f"The original document does not contain this unit: {unit.text.text[:60]!r}. "
                "Pass the file the units were read from, unchanged."
            )
        if unit.target is None:
            continue
        segment.target = _plain(unit.target)
        _place(segment, unit.target)
        if unit.role == "title":
            headings.setdefault(_flat(segment.source), segment.target)
    return titles | headings


def _fill_titles(manifest: dict[str, Any], titles: dict[str, str]) -> None:
    meta = manifest["meta"]
    for record in (*manifest["chapters"], *meta.get("toc_entries", [])):
        if translated := titles.get(_flat(record.get("title")), "").strip():
            record["title_translated"] = translated
    if manifest["fmt"] == "epub":
        if translated := titles.get(_flat(manifest["title"]), "").strip():
            meta["book_title_translated"] = translated
        if subjects := meta.get("epub_subjects"):
            meta["epub_subjects_translated"] = [
                titles.get(_flat(subject)) or subject for subject in subjects
            ]
