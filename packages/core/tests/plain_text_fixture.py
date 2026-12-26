"""Test-only plain-text fixture adapter for legacy domain tests.

The product imports EPUB only. Tests that need a compact synthetic source can still
write a text fixture; this module turns it into an in-memory Document at the test
boundary without restoring any production importer.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from wenyi_core.models import KIND_HEADING, KIND_TEXT, Chapter, Document, Segment

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_CHAPTER = re.compile(r"^(?:Chapter|第)\s*[0-9一二三四五六七八九十百零〇]+", re.I)


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "cp932", "gb18030", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def read_text(path: str, source_lang: str, target_lang: str) -> Document:
    content = _decode(Path(path).read_bytes())
    book_title = os.path.splitext(os.path.basename(path))[0]
    chapters: list[Chapter] = []
    current_title: str | None = None
    current_level = 1
    paragraphs: list[str] = []
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            text = "\n".join(paragraph).strip()
            if text:
                paragraphs.append(text)
            paragraph.clear()

    def flush_chapter() -> None:
        nonlocal current_title, current_level, paragraphs
        flush_paragraph()
        if current_title is None and not paragraphs:
            return
        title, level = (current_title, current_level) if current_title else (book_title, 1)
        idx = len(chapters)
        segments: list[Segment] = []
        heading = next(
            (line for line in content.splitlines() if line.strip() in {title, f"# {title}"}), None
        )
        if heading is not None and title != book_title:
            segments.append(Segment(index=0, source=title, kind=KIND_HEADING))
        segments.extend(
            Segment(index=pos, source=text, kind=KIND_TEXT)
            for pos, text in enumerate(paragraphs, start=len(segments))
        )
        chapters.append(
            Chapter(index=idx, title=title, segments=segments, meta={"heading_level": level})
        )
        current_title = None
        paragraphs = []

    for raw in content.splitlines():
        line = raw.strip()
        match = _HEADING.match(line)
        if match or (line and len(line) <= 80 and _CHAPTER.match(line)):
            flush_chapter()
            if match:
                current_level = len(match.group(1))
                current_title = match.group(2)
            else:
                current_level = 1
                current_title = line
            continue
        if not line:
            flush_paragraph()
            continue
        paragraph.append(raw)
    flush_chapter()
    if not chapters:
        chapters = [Chapter(index=0, title=book_title, segments=[Segment(index=0, source="")])]
    return Document(
        title=book_title,
        source_lang=source_lang,
        target_lang=target_lang,
        fmt="epub",
        source_path=os.path.abspath(path),
        chapters=chapters,
        meta={"epub_objects": 1},
    )
