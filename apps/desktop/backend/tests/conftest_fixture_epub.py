"""Test-only EPUB upload adapter for legacy text-based workflow fixtures.

Production accepts EPUB uploads only. Tests that write a short plain-text source keep
using the real Desktop HTTP/SQLite stack; this boundary wraps the upload in a minimal
valid EPUB so the real parser and workflow execute unchanged.
"""

from __future__ import annotations

import io
import os
import zipfile

import pytest
from starlette.datastructures import UploadFile


def escape(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def epub_chapters(chapters: list[tuple[str, str]], *, title: str = "Fixture") -> bytes:
    """Build one minimal valid EPUB from ``(chapter_name, paragraphs_text)`` items."""
    if not chapters:
        chapters = [("", "")]
    buffer = io.BytesIO()
    manifest = []
    spine = []
    nav_items = []
    files: dict[str, str] = {}
    for index, (chapter_title, text) in enumerate(chapters, start=1):
        href = f"ch{index}.xhtml"
        manifest.append(f'<item id="ch{index}" href="{href}" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="ch{index}"/>')
        label = chapter_title or title
        nav_items.append(f'<li><a href="{href}">{escape(label)}</a></li>')
        body = "".join(
            f"<p>{escape(part)}</p>"
            for part in (piece.strip() for piece in text.split("\n\n"))
            if part
        )
        heading = f"<h1>{escape(chapter_title)}</h1>" if chapter_title else ""
        files[href] = (
            '<html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>'
            f"{escape(label)}</title></head><body>{heading}{body or '<p></p>'}</body></html>"
        )

    def add(name: str, data: str, compression: int = zipfile.ZIP_DEFLATED) -> None:
        info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
        info.compress_type = compression
        archive.writestr(info, data)

    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        add("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        add(
            "META-INF/container.xml",
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" '
            'media-type="application/oebps-package+xml"/></rootfiles></container>',
        )
        add(
            "OEBPS/content.opf",
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            '<dc:identifier id="uid">fixture</dc:identifier>'
            f"<dc:title>{escape(title)}</dc:title><dc:language>en</dc:language></metadata>"
            f"<manifest>{''.join(manifest)}"
            '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            f"</manifest><spine>{''.join(spine)}</spine></package>",
        )
        for href, html in files.items():
            add(f"OEBPS/{href}", html)
        add(
            "OEBPS/nav.xhtml",
            '<html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Contents</title></head>'
            f'<body><nav epub:type="toc"><ol>{"".join(nav_items)}</ol></nav></body></html>',
        )
    return buffer.getvalue()


def _epub_bytes(text: str, title: str = "Fixture") -> bytes:
    return epub_chapters([("", text)], title=title)


@pytest.fixture(autouse=True)
def _epub_upload_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    import wenyi_backend.routers.projects as projects_router
    import wenyi_backend.source_upload as source_upload

    original_format = source_upload.input_format
    original_save = source_upload.save_source

    def input_format(file, fmt=None):
        name = file.filename or ""
        if os.path.splitext(name)[1].lower() == ".epub":
            return original_format(file, fmt)
        return "epub"

    async def save_source(pid, file, fmt=None, *, directory=None):
        name = file.filename or "source.txt"
        if os.path.splitext(name)[1].lower() == ".epub":
            return await original_save(pid, file, fmt, directory=directory)
        data = await file.read()
        text = data.decode("utf-8-sig", errors="replace")
        title = os.path.splitext(os.path.basename(name))[0] or "Fixture"
        package = _epub_bytes(text, title)
        wrapped = UploadFile(file=io.BytesIO(package), filename=f"{title}.epub")
        wrapped.size = len(package)
        return await original_save(pid, wrapped, "epub", directory=directory)

    monkeypatch.setattr(source_upload, "input_format", input_format)
    monkeypatch.setattr(source_upload, "save_source", save_source)
    monkeypatch.setattr(projects_router, "input_format", input_format)
    monkeypatch.setattr(projects_router, "save_source", save_source)
