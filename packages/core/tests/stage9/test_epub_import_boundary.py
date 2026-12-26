"""P0: EPUB entry points and Desktop startup do not import optional formats."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
FORBIDDEN_PREFIXES = (
    "pypdf",
    "markdown_it",
    "latex2mathml",
    "mdit_py_plugins",
    "wenyi_core.formats.ingest.pdf_reader",
    "wenyi_core.formats.ingest.pdf_babeldoc",
    "wenyi_core.formats.ingest.mineru_api",
    "wenyi_core.formats.ingest.mineru_epub",
    "wenyi_core.formats.ingest.docx_reader",
    "wenyi_core.formats.ingest.fb2_reader",
    "wenyi_core.formats.ingest.html_reader",
    "wenyi_core.formats.ingest.text_reader",
    "wenyi_core.formats.assemble.pdf_writer",
    "wenyi_core.formats.assemble.docx_writer",
    "wenyi_core.formats.assemble.html_writer",
    "wenyi_core.formats.assemble.text_writer",
    "wenyi_core.formats.markup.docx_styles",
    "wenyi_core.pipeline.annotate.docx_styles",
    "wenyi_core.pipeline.translate.babeldoc_context",
    "wenyi_core.formats.pdf_bridge",
    "wenyi_core.glossary.anki",
    "wenyi_desktop.babeldoc_plugin",
)

IMPORT_TARGETS = (
    "wenyi_core.formats.ingest.epub_reader",
    "wenyi_core.formats.assemble.epub_writer",
    "wenyi_core.formats.ingest.segmenter",
    "wenyi_core.formats.documents",
    "wenyi_core.pipeline.translate.translation",
    "wenyi_core.pipeline.autofix.review_autofix",
    "wenyi_core.pipeline.orchestrator",
    "wenyi_backend.application",
    "wenyi_desktop.main",
    "wenyi_desktop.workflow_child",
)


def _environment() -> dict[str, str]:
    env = os.environ.copy()
    roots = [
        REPO_ROOT / "packages" / "core",
        REPO_ROOT / "packages" / "cli",
        REPO_ROOT / "packages" / "backend",
        REPO_ROOT / "apps" / "api",
        REPO_ROOT / "apps" / "desktop" / "backend",
    ]
    env["PYTHONPATH"] = os.pathsep.join(str(root) for root in roots)
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    from importlib.metadata import version

    env["WENYI_DESKTOP_VERSION"] = version("wenyi-desktop")
    return env


def _is_forbidden(module: str) -> bool:
    return any(module == prefix or module.startswith(prefix + ".") for prefix in FORBIDDEN_PREFIXES)


def _run_probe(script: str, *args: str) -> dict:
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", script, *args],
        cwd=REPO_ROOT,
        env=_environment(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_epub_core_and_backend_imports_stay_inside_epub_boundary():
    script = """
import importlib, json, sys
targets = json.loads(sys.argv[1])
results = {}
for target in targets:
    before = set(sys.modules)
    importlib.import_module(target)
    results[target] = sorted(set(sys.modules) - before)
print(json.dumps(results))
"""
    result = _run_probe(script, json.dumps(IMPORT_TARGETS))
    for target, modules in result.items():
        bad = sorted(module for module in modules if _is_forbidden(module))
        assert not bad, f"{target} loaded optional modules: {bad}"


def test_desktop_startup_and_epub_project_read_do_not_load_optional_formats(tmp_path):
    script = """
import json, sys
from fastapi.testclient import TestClient
from wenyi_desktop.main import create_app

workspace = sys.argv[1]
app = create_app(workspace=workspace, api_token="stage9-token")
with TestClient(app, headers={"Authorization": "Bearer stage9-token"}) as client:
    response = client.get("/projects")
    assert response.status_code == 200, response.text
print(json.dumps(sorted(sys.modules)))
"""
    loaded = _run_probe(script, str(tmp_path / "desktop-workspace"))
    assert isinstance(loaded, list)
    bad = [module for module in loaded if _is_forbidden(module)]
    assert not bad, f"Desktop startup loaded optional modules: {bad}"
