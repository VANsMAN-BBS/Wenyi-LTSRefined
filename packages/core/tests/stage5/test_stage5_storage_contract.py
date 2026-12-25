"""Run the shared storage contract on FileStorage and SqliteStorage."""

from __future__ import annotations

import json

import pytest

from tests.stage5.storage_contract import (
    BACKENDS,
    CASES,
    EXPECTED_DIFFERENCES,
    postgres_contract_hook,
    run_storage_contract,
)


@pytest.mark.parametrize("backend", BACKENDS)
def test_storage_contract_all_cases(backend, tmp_path):
    report = run_storage_contract(backend, tmp_path / "contract")
    failed = [case for case in report["cases"] if case["status"] != "pass"]
    assert not failed, json.dumps(failed, ensure_ascii=False, indent=2)
    assert report["summary"] == {
        "cases": len(CASES),
        "passed": len(CASES),
        "failed": 0,
        "expected_differences": [
            "formal_artifact_write",
            "readonly_snapshot",
        ],
    }
    by_name = {case["name"]: case for case in report["cases"]}
    for case in report["cases"]:
        if case["expectation"] == "documented_difference":
            assert case["evidence"].get("verdict")
        else:
            assert case["expectation"] == "same"
    assert by_name["state_lock_nested_rollback"]["evidence"]["verdict"] == "transactional_rollback"
    if backend == "sqlite":
        assert (
            by_name["formal_artifact_write"]["evidence"]["verdict"]
            == "sqlite_accepts_generic_formal_write"
        )
        assert by_name["events_and_checkpoints"]["evidence"]["extra_event_fields"] == [
            "_id",
            "_ts",
        ]
    else:
        assert (
            by_name["formal_artifact_write"]["evidence"]["verdict"]
            == "file_rejects_formal_generic_write"
        )
        assert by_name["events_and_checkpoints"]["evidence"]["extra_event_fields"] == []
    assert by_name["readonly_snapshot"]["evidence"]["verdict"] == "readonly_inspection_unchanged"
    assert set(report["expected_differences"]) == set(EXPECTED_DIFFERENCES)


def test_postgres_hook_does_not_fake_results(monkeypatch):
    monkeypatch.delenv("WENYI_TEST_DATABASE_URL", raising=False)
    missing = postgres_contract_hook()
    assert missing["status"] == "not_run"
    assert missing["claimed"] is False
    assert missing["hook"] == "designed"
    configured = postgres_contract_hook("postgresql://example.invalid/not-a-real-service")
    assert configured["status"] == "not_run"
    assert configured["claimed"] is False
