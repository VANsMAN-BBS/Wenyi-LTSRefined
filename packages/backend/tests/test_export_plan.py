"""Platform-neutral export format and BabelDOC-only PDF policy."""

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from wenyi_backend import export_plan
from wenyi_backend.schemas import ExportRequest


def test_default_plan_policy_matches_source():
    fmt, options = export_plan.resolve_export(
        {"initialized": True, "fmt": "epub"},
        {"fmt": "epub", "meta": {}},
        ExportRequest(bilingual=True),
    )
    assert fmt == "epub"
    assert options["bilingual"] is True


def test_plan_requires_a_parse_not_translation_initialization():
    with pytest.raises(HTTPException) as error:
        export_plan.resolve_export({"initialized": False, "fmt": "epub"}, None, ExportRequest())
    assert error.value.status_code == 409
    fmt, _ = export_plan.resolve_export(
        {"initialized": False, "fmt": "epub"}, {"fmt": "epub", "meta": {}}, ExportRequest()
    )
    assert fmt == "epub"


@pytest.mark.parametrize(
    "retired", [{"pdf_engine": "removed-engine"}, {"punctuation_normalize": True}]
)
def test_retired_export_request_fields_are_rejected(retired):
    with pytest.raises(ValidationError, match=next(iter(retired))):
        ExportRequest.model_validate({"format": "epub", **retired})
    with pytest.raises(ValidationError, match="format"):
        ExportRequest.model_validate({"format": "pdf"})


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("book.tar.gz", "book"),
        ("book.txt", "book"),
        # A trailing dot is discarded by the filesystem, so "book." and "book"
        # name one file and the plan has to say which of them it means.
        ("book.", "book"),
        ("book .txt", "book"),
        # A reserved device name is refused by Windows no matter what follows it.
        ("CON", "_CON"),
        ("CON.txt", "_CON"),
        ("nul", "_nul"),
        # Only an exact device name is reserved; these are ordinary files.
        ("CONSOLE.txt", "CONSOLE"),
        ("COM10.txt", "COM10"),
        ("", "translation"),
        (".", "translation"),
    ],
)
def test_export_filename_reduces_the_stem_to_a_windows_safe_name(filename, expected):
    """The target name is the last place a bad source name can be repaired.

    The check is a pure function on purpose: this drive is ReFS, which accepts
    names NTFS refuses, so relying on the write failing would be green here and
    red on a user's NTFS machine.
    """
    project = {"source_meta": {"original_filename": filename}}
    assert export_plan.export_stem(filename) == expected
    assert export_plan.export_filename(project, "zh", "epub", False) == f"{expected}.zh.epub"


def test_export_filename_without_source_metadata_stays_usable():
    """A project that never recorded a source name still gets a nameable export."""
    assert export_plan.export_filename({}, "zh", "epub", True) == "translation.zh-bi.epub"
