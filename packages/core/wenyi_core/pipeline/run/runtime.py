"""Shared runtime owning Config, LLMClient and every model step for one Orchestrator.
This is neither a global singleton nor a guarantee of concurrent reuse across books.
Centralize construction to avoid duplicate clients/accounting or lost language state.
Restore manifest languages into config and all steps.
Compose one usage coordinator; own event sinks, language restoration and source hashes.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from wenyi_core import Aligner, Analyst, Polisher, Reviewer, TermExtractor, Translator
from wenyi_core.config import Config
from wenyi_core.files.source_hash import source_sha256
from wenyi_core.i18n.languages import (
    require_source_language,
    require_target_language,
    validate_run_languages,
)
from wenyi_core.llm.base import LLMClient
from wenyi_core.llm.factory import build_client
from wenyi_core.llm.routing import resolve_routes
from wenyi_core.llm.usage import validate_usage
from wenyi_core.storage import Storage
from wenyi_core.timing import RunTimer

from ..customization import BookCustomization
from .runtime_usage import UsageCoordinator


class PipelineRuntime:
    """Shared pipeline clients, model steps, accounting, languages and source identity."""

    def __init__(
        self,
        config: Config,
        client: LLMClient | None = None,
        storage: Storage | None = None,
        *,
        allow_glossary_notes: bool = False,
        customization: BookCustomization | None = None,
        workflow_run_id: str | None = None,
        require_glossary_pin: bool = False,
    ):
        """Initialize the shared LLM client, usage checkpoint and model steps."""
        self.storage = storage
        self.workflow_run_id = workflow_run_id
        self.require_glossary_pin = require_glossary_pin
        self._task_glossary: tuple[tuple[Any, ...], str] | None = None
        self._task_glossary_checked = False
        self._task_glossary_event_logged = False
        self.config = config
        self.customization = customization or BookCustomization()
        if customization is not None:
            customization.apply(config)
        self._allow_glossary_notes = allow_glossary_notes
        self.llm_config = config.llm.model_copy(deep=True)
        self.client = client or build_client(config)
        self._timer: RunTimer | None = None
        self.usage = UsageCoordinator(self.client)
        # The same steps an outside workflow would use, sharing one configuration.
        step = self.customization.step
        self.analyst: Analyst = step(Analyst).from_config(self.client, config)
        self.translator: Translator = step(Translator).from_config(self.client, config)
        self.reviewer: Reviewer = step(Reviewer).from_config(self.client, config)
        self.polisher: Polisher = step(Polisher).from_config(self.client, config)
        self.extractor: TermExtractor = step(TermExtractor).from_config(self.client, config)
        self.aligner: Aligner = step(Aligner).from_config(self.client, config)

    def require_glossary_note_access(self) -> None:
        """Check generation permission, independently of consuming saved glossary notes."""
        if self.config.pipeline.glossary_note_workers and not self._allow_glossary_notes:
            raise ValueError("Incremental glossary notes require an opted-in workflow runner.")

    def task_glossary_terms(self, store: Storage) -> list[Any]:
        """Return the immutable task glossary snapshot, never a live library reread.

        Direct library/SDK callers without a workflow run id and legacy tests keep the
        live-store fallback. Desktop workflow runners require a pin and fail clearly when
        it is missing rather than silently switching to a newer shared glossary.
        """
        if not self.workflow_run_id:
            return store.all_terms()
        if not self._task_glossary_checked:
            self._task_glossary_checked = True
            from wenyi_core.glossary.catalog import (
                GlossaryPinMissing,
                load_task_glossary_overlay,
                load_task_glossary_pin,
            )

            snapshot = load_task_glossary_pin(store, self.workflow_run_id)
            if snapshot is None:
                if self.require_glossary_pin:
                    raise GlossaryPinMissing(
                        f"Task {self.workflow_run_id} has no pinned glossary snapshot; "
                        "refusing to use the live shared glossary"
                    )
                return store.all_terms()
            overlay = load_task_glossary_overlay(store, self.workflow_run_id)
            pinned_sources = {term.source for term in snapshot.terms}
            merged = tuple(snapshot.terms) + tuple(
                term for term in overlay if term.source not in pinned_sources
            )
            self._task_glossary = (merged, snapshot.digest)
            if not self._task_glossary_event_logged:
                store.log_event(
                    "task_glossary_pinned",
                    task_id=self.workflow_run_id,
                    snapshot_digest=snapshot.digest,
                    term_count=len(snapshot.terms),
                )
                self._task_glossary_event_logged = True
        if self._task_glossary is None:
            if self.require_glossary_pin:
                from wenyi_core.glossary.catalog import GlossaryPinMissing

                raise GlossaryPinMissing(
                    f"Task {self.workflow_run_id} has no pinned glossary snapshot; "
                    "refusing to use the live shared glossary"
                )
            return store.all_terms()
        return list(self._task_glossary[0])

    def record_task_glossary_terms(self, store: Storage, terms: list[Any]) -> None:
        """Keep this task's own extracted terms visible without rereading the live library."""
        if not self.workflow_run_id or not terms:
            return
        if not self._task_glossary_checked:
            self.task_glossary_terms(store)
        if self._task_glossary is None:
            return
        from wenyi_core.glossary.catalog import record_task_glossary_overlay

        overlay = record_task_glossary_overlay(store, self.workflow_run_id, terms)
        current = list(self._task_glossary[0])
        seen = {term.source for term in current}
        for term in overlay:
            if term.source not in seen:
                current.append(term)
                seen.add(term.source)
        self._task_glossary = (tuple(current), self._task_glossary[1])

    def get_store(self, run_dir: str, *, create: bool = True) -> Storage:
        """Bind injected Web storage or construct CLI file storage at the boundary."""
        if self.storage is not None:
            return self.storage
        from wenyi_core.storage.file import FileStorage

        return FileStorage(run_dir, create=create)

    @contextmanager
    def track_workflow(self, operation: str) -> Iterator[None]:
        """Count nested stage entry points once, as part of their outer workflow."""
        if self._timer is not None:
            yield
            return
        with RunTimer(operation) as timer:
            self._timer = timer
            try:
                yield
            finally:
                self._timer = None

    def bind_timing(self, store: Storage) -> None:
        """Attach timing after source validation or a successful manifest commit."""
        if self._timer is not None:
            self._timer.store = store

    # Events and usage.
    def log_event(self, store: Storage, event: str, **payload: Any) -> None:
        """Append a run-level event to the current book's event log."""
        store.log_event(event, **payload)

    def bind_llm_events(self, store: Storage) -> None:
        """Append provider retry events to the current book log as they occur."""
        validate_usage(store.load_usage())
        self.client.set_event_sink(store.log_event)
        store.log_event(
            "llm_routing_plan",
            routes={
                operation: route.describe()
                for operation, route in resolve_routes(self.llm_config).items()
            },
        )

    # Source identity.
    def ensure_store_source(self, store: Storage, input_path: str) -> str:
        """Validate that candidate state belongs to the current input."""
        validate_run_languages(
            store.load_manifest(), self.config.source_lang, self.config.target_lang
        )
        digest = store.ensure_source_identity(
            input_path,
            actual_sha256=source_sha256(input_path),
        )
        self.bind_timing(store)
        return digest

    # Language resolution.
    def apply_language(self, lang: str, *, source_identity: str = "") -> None:
        """Apply detected source language to config and all steps after auto detection."""
        resolved = lang or self.config.source_lang
        source = require_source_language(resolved)
        target = require_target_language(self.config.target_lang)
        if source and target and source == target:
            raise ValueError(
                f"Source and target languages are identical ({source}); no translation is needed. "
                "Change language.source or language.target in config.yaml."
            )
        self.config.source_lang = source
        self.config.target_lang = target
        self.config.freeze_language_policies(source_identity)
        for step in (
            self.analyst,
            self.translator,
            self.reviewer,
            self.polisher,
            self.extractor,
            self.aligner,
        ):
            step.refresh_languages()

    def apply_manifest_languages(self, manifest: dict[str, Any]) -> None:
        """Restore saved source/target languages and propagate them to all steps."""
        validate_run_languages(manifest, self.config.source_lang, self.config.target_lang)
        self.apply_language(
            manifest["source_lang"], source_identity=manifest.get("source_sha256", "")
        )
