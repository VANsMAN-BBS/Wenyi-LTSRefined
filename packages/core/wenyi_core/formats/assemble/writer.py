"""Public entry point for EPUB translation assembly."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Literal

from ...i18n.policy.models import PolicyContext, PolicyPlan
from ...i18n.policy.resolver import resolve_policy
from ...models.document import uses_epub_template
from .about import AboutPage
from .epub_writer import _assemble_epub, _build_epub_from_chapters
from .export_view import AssembleStore, ExportViewStore
from .writer_common import _default_out, _ensure_parent_dir, _manifest_target_lang

__all__ = ["assemble"]

logger = logging.getLogger(__name__)


def _write_warnings_sidecar(out_path: str, warnings: list[str]) -> None:
    """Write the export warning list beside the artifact so export results stay queryable."""
    sidecar = Path(f"{out_path}.warnings.json")
    sidecar.write_text(json.dumps(warnings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validate_output_path(
    store: AssembleStore, manifest: dict, source: str, destination: str
) -> None:
    """Protect the original source from being overwritten by an export."""
    del store, manifest
    if os.path.realpath(destination) == os.path.realpath(source):
        raise ValueError("--out must not point at the source file; choose a different output path")


def assemble(
    store: AssembleStore,
    source_path: str,
    out_path: str | None = None,
    out_format: str | None = None,
    *,
    bilingual: bool = False,
    order: Literal["target_first", "source_first"] = "target_first",
    preserve_source_style: bool = False,
    about_page: bool = True,
    language_policy: PolicyPlan | None = None,
    warnings: list[str] | None = None,
) -> str:
    """Generate translated EPUB output using the original layout and resources.

    ``out_format`` is EPUB only. With bilingual=True, source text is included in the
    requested order. preserve_source_style reuses original styles instead of muted CSS.
    about_page appends the translation about page.
    """
    if out_format is not None and out_format != "epub":
        raise ValueError(f"Unsupported output format: {out_format} (supported: epub)")
    out_format = "epub"
    m = store.load_manifest()
    if language_policy is None:
        language_policy = resolve_policy(
            PolicyContext(
                m.get("source_lang", "auto"),
                _manifest_target_lang(m),
                phase="export",
                format="epub",
                backend="native",
                source_identity=m.get("source_sha256", ""),
                bilingual=bilingual,
                order=order,
                preserve_source_style=preserve_source_style,
                about_page=about_page,
            )
        )
    if (
        language_policy.context.phase != "export"
        or language_policy.context.format != "epub"
        or language_policy.context.backend != "native"
    ):
        raise ValueError("Export language policy does not match the actual output format")
    view = (
        store
        if isinstance(store, ExportViewStore)
        else ExportViewStore(store, plan=language_policy)
    )
    m = view.load_manifest()
    if out_path is not None:
        validate_output_path(store, m, source_path, out_path)
    out_path = out_path or _default_out(
        source_path,
        "epub",
        bilingual=bilingual,
        target_lang=_manifest_target_lang(m),
    )
    _ensure_parent_dir(out_path)
    about = (
        AboutPage(language_policy.export.language_tag, language_policy.export.about_locale)
        if about_page
        else None
    )
    writer = (
        _assemble_epub
        if uses_epub_template(m.get("fmt"), m.get("meta")) and source_path.lower().endswith(".epub")
        else _build_epub_from_chapters
    )
    collected_warnings = warnings if warnings is not None else []
    result = writer(
        view,
        source_path,
        out_path,
        bilingual=bilingual,
        order=order,
        preserve_source_style=preserve_source_style,
        about=about,
        warnings=collected_warnings,
    )
    if collected_warnings:
        for message in collected_warnings:
            logger.warning("%s", message)
        _write_warnings_sidecar(out_path, collected_warnings)
    return result
