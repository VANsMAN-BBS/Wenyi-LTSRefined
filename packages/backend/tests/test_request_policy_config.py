"""Global request policy settings persistence, validation and snapshot semantics."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from wenyi_backend.application import create_app
from wenyi_backend.config_documents import (
    config_from_document,
    global_document,
    project_document,
    runtime_document,
)
from wenyi_backend.context import use_context
from wenyi_backend.global_settings import GlobalSettings, validate_settings
from wenyi_core.config import Config


def test_request_policy_is_global_only_and_round_trips_snapshots():
    config = Config.from_dict(
        {
            "llm": {
                "preset": "fake",
                "request_policy": {
                    "streaming": {"enabled": True, "fallback_to_non_stream": False},
                    "timeouts": {"first_token_seconds": 90, "total_request_seconds": 600},
                    "concurrency": {"translation_tasks": 2, "provider_requests": 2},
                    "retry": {"max_retries": 2, "jitter": False},
                },
            }
        }
    )
    glob = global_document(config)
    snapshot = runtime_document(config)
    project = project_document(config)
    assert glob["llm"]["request_policy"]["streaming"]["enabled"] is True
    assert snapshot["llm"]["request_policy"]["timeouts"]["first_token_seconds"] == 90
    assert "request_policy" not in project["llm"]
    restored = config_from_document(snapshot)
    assert restored.llm.request_policy == config.llm.request_policy
    restored_global = config_from_document(glob)
    assert restored_global.llm.request_policy == config.llm.request_policy


def test_frozen_job_snapshot_does_not_absorb_later_global_policy_changes():
    original = Config.from_dict(
        {"llm": {"preset": "fake", "request_policy": {"retry": {"max_retries": 1}}}}
    )
    snapshot = runtime_document(original)
    changed = Config.from_dict(
        {
            "llm": {
                "preset": "fake",
                "request_policy": {
                    "streaming": {"enabled": True},
                    "retry": {"max_retries": 7},
                },
            }
        }
    )
    assert changed.llm.request_policy.retry.max_retries == 7
    resumed = config_from_document(snapshot)
    assert resumed.llm.request_policy.retry.max_retries == 1
    assert resumed.llm.request_policy.streaming.enabled is False


def test_invalid_request_policy_in_global_yaml_is_rejected_without_changing_config():
    valid = validate_settings("llm:\n  preset: fake\n", "标准翻译")
    old = valid.llm.request_policy.model_dump()
    with pytest.raises(ValueError, match="first_token_seconds"):
        validate_settings(
            "llm:\n  preset: fake\n  request_policy:\n    timeouts:\n"
            "      first_token_seconds: 700\n      total_request_seconds: 600\n",
            "标准翻译",
        )
    with pytest.raises(ValueError, match="unexpected_policy_key"):
        validate_settings(
            "llm:\n  preset: fake\n  request_policy:\n    unexpected_policy_key: true\n",
            "标准翻译",
        )
    assert valid.llm.request_policy.model_dump() == old


def test_settings_api_persists_request_policy_and_rejects_invalid_update(backend_context):
    class Store:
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

    context = replace(backend_context, settings_store=Store())
    with use_context(context):
        client = TestClient(create_app(context))
        try:
            before = client.get("/settings")
            assert before.status_code == 200
            effective = before.json()["effective"]
            assert effective["llm"]["request_policy"]["streaming"]["enabled"] is False
            effective["llm"]["request_policy"]["streaming"]["enabled"] = True
            effective["llm"]["request_policy"]["retry"]["max_retries"] = 2
            saved = client.put(
                "/settings",
                json={
                    "yaml": json.dumps(effective),
                    "revision": before.json()["revision"],
                    "default_template": "标准翻译",
                },
            )
            assert saved.status_code == 200, saved.text
            assert (
                saved.json()["effective"]["llm"]["request_policy"]["streaming"]["enabled"] is True
            )
            revision = saved.json()["revision"]
            invalid = dict(effective)
            invalid = json.loads(json.dumps(effective))
            invalid["llm"]["request_policy"]["timeouts"]["first_token_seconds"] = 9999
            rejected = client.put(
                "/settings",
                json={
                    "yaml": json.dumps(invalid),
                    "revision": revision,
                    "default_template": "标准翻译",
                },
            )
            assert rejected.status_code == 422
            after = client.get("/settings")
            assert after.json()["revision"] == revision
            assert (
                after.json()["effective"]["llm"]["request_policy"]["streaming"]["enabled"] is True
            )
            assert after.json()["effective"]["llm"]["request_policy"]["retry"]["max_retries"] == 2
        finally:
            client.close()
