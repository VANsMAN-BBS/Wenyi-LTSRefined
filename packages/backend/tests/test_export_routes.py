"""Export submission fails cleanly without blocking active workflows."""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from wenyi_backend.context import ExportAdmission
from wenyi_backend.routers import export
from wenyi_backend.schemas import ExportRequest


def test_export_defaults_and_failure_records(monkeypatch, backend_context):
    source_fmt, meta, expected = "epub", {}, "epub"
    from wenyi_core.config import Config

    records, statuses = [], []
    monkeypatch.setattr(
        export, "effective_config", lambda project: Config.from_dict({"llm": {"preset": "fake"}})
    )
    monkeypatch.setattr(
        export,
        "require_project",
        lambda pid: {"id": pid, "fmt": source_fmt, "initialized": True, "status": "translating"},
    )
    monkeypatch.setattr(
        export,
        "storage_for",
        lambda pid: SimpleNamespace(
            load_manifest=lambda: {"fmt": source_fmt, "meta": meta}, close=lambda: None
        ),
    )

    def admit(pid, fmt, opts, run, config, *, source):
        records.append((fmt, opts))
        return ExportAdmission(9, 7, run, created=True)

    backend_context.exports.admit_export.side_effect = admit
    backend_context.exports.fail_export_admission.side_effect = lambda job, error: statuses.append(
        (9, "error", {"error": error})
    )

    async def unavailable(*args, **kwargs):
        return None

    monkeypatch.setattr(export, "enqueue", unavailable)
    with pytest.raises(HTTPException) as raised:
        asyncio.run(export.create_export("p", ExportRequest()))
    assert raised.value.status_code == 503
    assert records[0][0] == expected
    assert statuses[0][:2] == (9, "error")
