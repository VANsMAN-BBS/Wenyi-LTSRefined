"""Independent shared glossary libraries, project links and import/export."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from wenyi_core.glossary.catalog import (
    GlossaryCatalog,
    GlossaryCatalogError,
    GlossaryLibraryExistsError,
    GlossaryLibraryInUseError,
    GlossaryTermConflictError,
)
from wenyi_core.models.glossary import GlossaryTerm

from ..context import current_context
from ..errors import ApiError
from .dependencies import require_project

router = APIRouter(tags=["glossary-libraries"])


class LibraryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    source_lang: str = Field(min_length=1, max_length=32)
    target_lang: str = Field(min_length=1, max_length=32)
    description: str = ""


class LibraryUpdate(BaseModel):
    name: str | None = None
    source_lang: str | None = None
    target_lang: str | None = None
    description: str | None = None


class LibraryTerm(BaseModel):
    source: str = Field(min_length=1)
    target: str = Field(min_length=1)
    reading: str = ""
    type: str = "term"
    gender: str = ""
    aliases: list[str] = []
    first_chapter: int | None = None
    note: str = ""
    status: str = "ok"


class LibraryImport(BaseModel):
    format: Literal["json", "csv"] = "json"
    content: str
    on_conflict: Literal["skip", "replace", "error"] = "skip"


class LibraryLink(BaseModel):
    priority: int = 100
    enabled: bool = True


@contextmanager
def _catalog():
    factory = getattr(current_context(), "glossary_catalog", None)
    if factory is None:
        raise ApiError(
            "glossary_unavailable",
            503,
            "Independent glossary libraries are unavailable on this host",
        )
    catalog: GlossaryCatalog = factory()
    try:
        yield catalog
    finally:
        catalog.close()


def _raise(error: Exception) -> None:
    if isinstance(error, KeyError):
        raise HTTPException(404, "glossary library or term not found") from None
    if isinstance(
        error,
        (
            GlossaryLibraryExistsError,
            GlossaryLibraryInUseError,
            GlossaryTermConflictError,
        ),
    ):
        raise HTTPException(409, str(error)) from None
    if isinstance(error, GlossaryCatalogError):
        raise HTTPException(409, str(error)) from None
    if isinstance(error, ValueError):
        raise HTTPException(422, str(error)) from None
    raise error


def _term(body: LibraryTerm) -> GlossaryTerm:
    if not body.source.strip() or not body.target.strip():
        raise HTTPException(422, "Term source and target must not be empty")
    return GlossaryTerm(
        source=body.source.strip(),
        target=body.target.strip(),
        reading=body.reading,
        type=body.type,
        gender=body.gender,
        aliases=body.aliases,
        first_chapter=body.first_chapter,
        note=body.note,
        status=body.status,
    )


def _term_out(term: GlossaryTerm) -> dict[str, Any]:
    return vars(term).copy()


@router.get("/glossary/libraries")
def list_libraries() -> list[dict]:
    with _catalog() as catalog:
        return [library.to_dict() for library in catalog.list_libraries()]


@router.post("/glossary/libraries", status_code=201)
def create_library(body: LibraryCreate) -> dict:
    with _catalog() as catalog:
        try:
            library = catalog.create_library(
                body.name,
                body.source_lang,
                body.target_lang,
                description=body.description,
            )
        except Exception as error:
            _raise(error)
        return library.to_dict()


@router.patch("/glossary/libraries/{library_id}")
def update_library(library_id: str, body: LibraryUpdate) -> dict:
    with _catalog() as catalog:
        try:
            library = catalog.update_library(
                library_id,
                name=body.name,
                description=body.description,
                source_lang=body.source_lang,
                target_lang=body.target_lang,
            )
        except Exception as error:
            _raise(error)
        return library.to_dict()


@router.delete("/glossary/libraries/{library_id}")
def delete_library(library_id: str, force: bool = Query(False)) -> dict:
    with _catalog() as catalog:
        try:
            deleted = catalog.delete_library(library_id, force=force)
        except Exception as error:
            _raise(error)
        if not deleted:
            raise HTTPException(404, "glossary library not found")
    return {"message": "deleted"}


@router.get("/glossary/libraries/{library_id}/terms")
def list_library_terms(library_id: str) -> list[dict]:
    with _catalog() as catalog:
        try:
            catalog.get_library(library_id)
            return [_term_out(term) for term in catalog.list_terms(library_id)]
        except Exception as error:
            _raise(error)
    raise HTTPException(404, "glossary library not found")


@router.post("/glossary/libraries/{library_id}/terms", status_code=201)
def add_library_term(library_id: str, body: LibraryTerm) -> dict:
    with _catalog() as catalog:
        try:
            catalog.upsert_term(library_id, _term(body))
            term = catalog.get_term(library_id, body.source.strip())
        except Exception as error:
            _raise(error)
        return _term_out(term) if term is not None else {}


@router.put("/glossary/libraries/{library_id}/terms/{source:path}")
def update_library_term(library_id: str, source: str, body: LibraryTerm) -> dict:
    with _catalog() as catalog:
        try:
            catalog.update_term(library_id, source, _term(body))
            term = catalog.get_term(library_id, body.source.strip())
        except Exception as error:
            _raise(error)
        return _term_out(term) if term is not None else {}


@router.delete("/glossary/libraries/{library_id}/terms/{source:path}")
def delete_library_term(library_id: str, source: str) -> dict:
    with _catalog() as catalog:
        try:
            if not catalog.delete_term(library_id, source):
                raise HTTPException(404, "term not found")
        except Exception as error:
            _raise(error)
    return {"message": "deleted"}


@router.post("/glossary/libraries/{library_id}/import")
def import_library(library_id: str, body: LibraryImport) -> dict:
    with _catalog() as catalog:
        try:
            library = catalog.get_library(library_id)
            if body.format == "json":
                import json

                payload = json.loads(body.content)
                raw_terms = payload.get("terms") if isinstance(payload, dict) else payload
                if not isinstance(raw_terms, list):
                    raise ValueError("Glossary import JSON must contain a terms list")
                counts = catalog.import_terms(library_id, raw_terms, on_conflict=body.on_conflict)
            else:
                import csv
                import io

                reader = csv.DictReader(io.StringIO(body.content.lstrip("\ufeff")))
                rows = [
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
                    for row in reader
                    if row.get("source") or row.get("target")
                ]
                counts = catalog.import_terms(library_id, rows, on_conflict=body.on_conflict)
        except Exception as error:
            _raise(error)
        return {"library_id": library.library_id, **counts}


@router.get("/glossary/libraries/{library_id}/export")
def export_library(library_id: str, format: Literal["json", "csv"] = Query("json")) -> Response:
    with _catalog() as catalog:
        try:
            catalog.get_library(library_id)
            content = catalog.export_library(library_id, format=format)
        except Exception as error:
            _raise(error)
    media = "application/json" if format == "json" else "text/csv"
    return Response(
        content,
        media_type=media,
        headers={"Content-Disposition": f"attachment; filename=glossary-{library_id}.{format}"},
    )


@router.get("/projects/{pid}/glossary/libraries")
def project_libraries(pid: str) -> list[dict]:
    require_project(pid)
    with _catalog() as catalog:
        links = []
        for link in catalog.project_links(pid):
            try:
                library = catalog.get_library(link.library_id).to_dict()
            except KeyError:
                library = {"library_id": link.library_id, "missing": True}
            links.append({**link.to_dict(), "library": library})
        return links


@router.post("/projects/{pid}/glossary/libraries/{library_id}")
def link_project_library(pid: str, library_id: str, body: LibraryLink) -> dict:
    require_project(pid)
    with _catalog() as catalog:
        try:
            link = catalog.link_project(
                pid, library_id, priority=body.priority, enabled=body.enabled
            )
        except Exception as error:
            _raise(error)
        return link.to_dict()


@router.delete("/projects/{pid}/glossary/libraries/{library_id}")
def unlink_project_library(pid: str, library_id: str) -> dict:
    require_project(pid)
    with _catalog() as catalog:
        try:
            removed = catalog.unlink_project(pid, library_id)
        except Exception as error:
            _raise(error)
        if not removed:
            raise HTTPException(404, "project library link not found")
    return {"message": "unlinked"}
