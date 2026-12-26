"""Native save planning and bounded, project-owned export transport."""

from __future__ import annotations

import csv
import io

import pytest
from conftest_fixture_epub import epub_chapters
from fastapi.testclient import TestClient
from wenyi_backend.context import current_context
from wenyi_core.models.document import Chapter, Document, Segment
from wenyi_core.models.glossary import GlossaryTerm
from wenyi_desktop import main


@pytest.fixture
def desktop_exports(desktop_context):
    backend = desktop_context.repository
    pid = current_context().repository.create_project("Example", "en", "zh", {})
    source = backend.project_dir(pid) / "source.epub"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(epub_chapters([("One", "A paragraph.")], title="Example"))
    store = backend.storage_for(pid)
    store.init_from_document(
        Document(
            title="Example",
            source_path=str(source),
            fmt="epub",
            source_lang="en",
            target_lang="zh",
            chapters=[Chapter(index=0, title="One", segments=[Segment(index=0, source="Text")])],
        )
    )
    current_context().repository.set_project_source(
        pid,
        source_path=str(source),
        book_title="Example",
        source_sha256=store.load_manifest()["source_sha256"],
        fmt="epub",
        source_meta={"original_filename": "Example book.epub"},
    )
    store.close()
    client = TestClient(main.create_app(context=desktop_context))
    try:
        yield client, backend, pid
    finally:
        client.close()


@pytest.mark.parametrize("bilingual", [False, True])
def test_plan_is_side_effect_free_and_matches_export_filename(desktop_exports, bilingual):
    client, backend, pid = desktop_exports
    before = (backend.list_exports(pid), backend.all_jobs())
    response = client.post(
        f"/desktop/projects/{pid}/exports/plan", json={"format": "epub", "bilingual": bilingual}
    )
    assert response.status_code == 200, response.text
    plan = response.json()
    assert plan["filename"] == f"Example book.zh{'-bi' if bilingual else ''}.epub"
    assert plan["request"]["format"] == "epub"
    assert plan["request"]["bilingual"] is bilingual
    assert plan["protected_roots"] == [str(backend.workspace.resolve())]
    assert (backend.list_exports(pid), backend.all_jobs()) == before


def test_retired_export_formats_are_rejected(desktop_exports):
    client, backend, pid = desktop_exports
    for fmt in ("txt", "markdown", "html", "docx", "pdf"):
        response = client.post(f"/desktop/projects/{pid}/exports/plan", json={"format": fmt})
        assert response.status_code == 422, response.text
    assert backend.list_exports(pid) == []


@pytest.mark.parametrize("fmt", ["csv", "json"])
def test_glossary_plan_is_side_effect_free_and_matches_download(desktop_exports, fmt):
    client, backend, pid = desktop_exports
    terms = [
        GlossaryTerm(source="文译", target="Wenyi", note='A "quoted", multiline\nnote'),
        GlossaryTerm(source="東京", target="Tokyo", reading="とうきょう", type="place"),
    ]
    store = backend.storage_for(pid)
    try:
        for term in terms:
            store.upsert_term(term)
    finally:
        store.close()
    before = (backend.list_exports(pid), backend.all_jobs())
    response = client.get(f"/desktop/projects/{pid}/glossary/plan?format={fmt}")
    assert response.status_code == 200, response.text
    plan = response.json()
    assert plan == {
        "filename": f"glossary-{pid}.{fmt}",
        "extension": fmt,
        "label": fmt.upper(),
        "request": None,
        "protected_roots": [str(backend.workspace.resolve())],
    }
    content = client.get(f"/projects/{pid}/glossary/export?format={fmt}")
    assert content.status_code == 200, content.text
    assert plan["filename"] in content.headers["content-disposition"]
    assert int(content.headers["content-length"]) == len(content.content)
    rows = content.json() if fmt == "json" else list(csv.DictReader(io.StringIO(content.text)))
    by_source = {row["source"]: row for row in rows}
    assert set(by_source) == {term.source for term in terms}
    for term in terms:
        assert by_source[term.source]["target"] == term.target
        assert by_source[term.source]["reading"] == term.reading
        assert by_source[term.source]["note"] == term.note
    assert (backend.list_exports(pid), backend.all_jobs()) == before


def test_glossary_plan_rejects_missing_project_and_unknown_format(desktop_exports):
    client, _, pid = desktop_exports
    assert client.get("/desktop/projects/missing/glossary/plan?format=json").status_code == 404
    assert client.get(f"/desktop/projects/{pid}/glossary/plan?format=apkg").status_code == 422


def publish(backend, pid, fmt, content):
    export_id = backend.create_export(pid, fmt, {})
    root = backend.project_dir(pid) / "exports" / str(export_id)
    root.mkdir(parents=True)
    file = root / f"Example.zh.{fmt}"
    file.write_bytes(content)
    backend.publish_export(pid, export_id, str(file))
    return export_id, file


def test_native_content_is_project_scoped_and_requires_published_status(desktop_exports):
    client, backend, pid = desktop_exports
    export_id, _ = publish(backend, pid, "epub", b"translation")
    other = current_context().repository.create_project("Other", "en", "zh", {})
    for suffix in ("plan", "content"):
        assert (
            client.get(f"/desktop/projects/{other}/exports/{export_id}/{suffix}").status_code == 404
        )
    pending = backend.create_export(pid, "epub", {})
    assert client.get(f"/desktop/projects/{pid}/exports/{pending}/content").status_code == 404
    response = client.get(f"/desktop/projects/{pid}/exports/{export_id}/content")
    assert response.content == b"translation"
    assert response.headers["content-length"] == "11"


@pytest.mark.parametrize("native", [False, True])
def test_disconnect_closes_export_stream(desktop_exports, monkeypatch, native):
    import asyncio

    from starlette.requests import ClientDisconnect
    from wenyi_backend.routers import export
    from wenyi_desktop.routers import desktop_export

    _, backend, pid = desktop_exports
    export_id, output = publish(backend, pid, "epub", b"translation")
    opened = []
    original = backend.open_export

    def capture(*args, **kwargs):
        stream, file = original(*args, **kwargs)
        opened.append(stream)
        return stream, file

    monkeypatch.setattr(backend, "open_export", capture)
    response = (desktop_export.save_content if native else export.download_export)(pid, export_id)
    for _ in range(5):
        publish(backend, pid, "epub", b"newer")
    assert all(row["id"] != export_id for row in backend.list_exports(pid))
    assert output.exists()

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        if message["type"] == "http.response.body":
            raise OSError("Client disconnected")

    async def disconnected():
        with pytest.raises(ClientDisconnect):
            await response(
                {"type": "http", "method": "GET", "asgi": {"spec_version": "2.4"}}, receive, send
            )
        assert opened[0].closed
        assert not output.exists()
        assert backend._get("exports", export_id) is None

    asyncio.run(disconnected())


@pytest.mark.parametrize("missing", ["new", "removed"])
def test_plan_and_project_reads_never_create_missing_domain_state(desktop_context, missing):
    import shutil

    backend = desktop_context.repository
    pid = backend.create_project("Missing state", "en", "zh", {})
    root = backend.project_dir(pid)
    if missing == "removed":
        store = backend.storage_for(pid)
        store.write_artifact("preview.json", {"title": "Previously parsed"})
        store.close()
        shutil.rmtree(root)
    assert not root.exists()
    before = (backend.list_exports(pid), backend.all_jobs())
    client = TestClient(main.create_app(context=desktop_context))
    try:
        project = client.get(f"/projects/{pid}")
        assert project.status_code == 200
        assert project.json()["initialized"] is False
        assert client.get("/projects").status_code == 200
        for route, status in (
            ("chapters", 200),
            ("chapters/0", 404),
            ("review/0", 404),
            ("preview", 409),
        ):
            assert client.get(f"/projects/{pid}/{route}").status_code == status
        response = client.post(f"/desktop/projects/{pid}/exports/plan", json={"format": "epub"})
        assert response.status_code == 409
        assert not root.exists()
        assert (backend.list_exports(pid), backend.all_jobs()) == before
    finally:
        client.close()
