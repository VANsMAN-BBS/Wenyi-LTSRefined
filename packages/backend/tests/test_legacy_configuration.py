"""Legacy global YAML remains loadable while truly invalid saved settings are reported safely."""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient
from wenyi_backend.application import create_app
from wenyi_backend.config_documents import global_document
from wenyi_backend.context import use_context
from wenyi_backend.global_settings import GlobalSettings, validate_settings
from wenyi_core.config import Config


def test_global_yaml_with_retired_pdf_fields_is_migrated_on_load():
    config = validate_settings(
        "llm: {preset: fake}\n"
        "pipeline:\n"
        "  review: false\n"
        "  pdf_backend: mineru\n"
        "  babeldoc_bridge_url: http://127.0.0.1:8765\n"
        "  babeldoc_pages: '15'\n"
        "  babeldoc_timeout: 600\n",
        "标准翻译",
    )
    assert config.pipeline.review is False
    document = global_document(config)
    assert "pdf_backend" not in document["pipeline"]
    assert "babeldoc_bridge_url" not in document["pipeline"]
    assert "babeldoc_pages" not in document["pipeline"]
    assert "babeldoc_timeout" not in document["pipeline"]


def test_invalid_saved_global_settings_return_422_instead_of_500(backend_context):
    class BrokenSettings:
        def load(self, *, connection=None):
            raise ValueError("Saved configuration is invalid")

        def defaults(self):
            raise ValueError("Saved configuration is invalid")

    context = replace(backend_context, settings_store=BrokenSettings())
    with use_context(context):
        client = TestClient(create_app(context), raise_server_exceptions=False)
        try:
            response = client.get("/settings")
        finally:
            client.close()
    assert response.status_code == 422
    assert "Saved configuration is invalid" in response.text


def test_valid_global_settings_round_trip(backend_context):
    class MemorySettings:
        def __init__(self):
            self.saved = None
            self.revision = 0

        def load(self, *, connection=None):
            if self.saved is None:
                return GlobalSettings(Config())
            return GlobalSettings(self.saved, "标准翻译", self.revision)

        def defaults(self):
            return Config()

        def save(self, value, default_template, revision, **kwargs):
            assert revision == self.revision
            config = validate_settings(value, default_template)
            self.saved = config
            self.revision += 1
            return GlobalSettings(config, default_template, self.revision)

    store = MemorySettings()
    context = replace(backend_context, settings_store=store)
    with use_context(context):
        client = TestClient(create_app(context))
        try:
            before = client.get("/settings")
            assert before.status_code == 200
            yaml_text = before.json()["yaml"]
            saved = client.put(
                "/settings",
                json={
                    "yaml": yaml_text,
                    "revision": before.json()["revision"],
                    "default_template": "标准翻译",
                },
            )
            assert saved.status_code == 200, saved.text
            assert saved.json()["revision"] == before.json()["revision"] + 1
        finally:
            client.close()
