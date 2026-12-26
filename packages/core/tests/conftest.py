"""Shared pytest fixtures for core tests."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from tests.plain_text_fixture import read_text as _fixture_read_text


@pytest.fixture(autouse=True)
def _epub_only_product_with_text_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep legacy domain tests concise without restoring a production text importer."""
    import wenyi_core.formats.documents as documents
    import wenyi_core.formats.ingest.segmenter as segmenter
    import wenyi_core.pipeline.prepare.input_preparation as input_preparation

    original_load = segmenter.load_document
    original_title = documents.book_title

    def load_document(path, source_lang, target_lang, split_segments=0, **kwargs):
        if os.path.splitext(str(path))[1].lower() != ".epub":
            doc = _fixture_read_text(str(path), source_lang, target_lang)
            if split_segments and split_segments > 0:
                segmenter.split_long_segments(doc.chapters, split_segments)
            return doc
        return original_load(
            path, source_lang, target_lang, split_segments=split_segments, **kwargs
        )

    def book_title(path):
        if os.path.splitext(str(path))[1].lower() != ".epub":
            return os.path.splitext(os.path.basename(str(path)))[0]
        return original_title(path)

    monkeypatch.setattr(segmenter, "load_document", load_document)
    monkeypatch.setattr(input_preparation, "load_document", load_document)
    monkeypatch.setattr(input_preparation, "book_title", book_title)
    monkeypatch.setattr(documents, "book_title", book_title)


_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\].*?\x07|\r")


_CORE_TESTS_DIR = Path(__file__).resolve().parent


def plain_text(value: str) -> str:
    """Strip ANSI/control sequences so CLI assertions stay stable under Rich."""
    return _ANSI_RE.sub("", value)


@pytest.fixture(autouse=True)
def _plain_rich_console(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prefer colorless consoles in tests; Progress may still emit markup."""
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.delenv("FORCE_COLOR", raising=False)

    from rich.console import Console as RichConsole

    def console_factory(*args, **kwargs):
        kwargs = dict(kwargs)
        kwargs["no_color"] = True
        kwargs.setdefault("force_terminal", False)
        return RichConsole(*args, **kwargs)

    monkeypatch.setattr("rich.console.Console", console_factory)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Turn warnings into errors for the core test suite.

    The repository-wide ``filterwarnings`` ini only pins individual messages
    to errors. This hook adds a blanket warnings-as-errors filter to the core
    domain first, so new warnings fail loudly here; other domains can adopt
    the same policy incrementally. Tests that declare their own
    ``filterwarnings`` marks keep control of their warning filters.

    ``PytestUnraisableExceptionWarning`` stays recording-only: it is raised for
    garbage-collected leftovers of earlier tests, so failing the currently
    running test would attribute the failure to the wrong test.
    """
    for item in items:
        if not item.path.is_relative_to(_CORE_TESTS_DIR):
            continue
        if item.get_closest_marker("filterwarnings") is None:
            item.add_marker(
                pytest.mark.filterwarnings(
                    "error",
                    "always::pytest.PytestUnraisableExceptionWarning",
                )
            )
