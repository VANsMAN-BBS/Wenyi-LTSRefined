# Using Wenyi Personal

## Create a project

Choose **New project**, select an `.epub` book, choose source and target languages, and choose the
strategy, precision mode and optional glossary notes. Click **Create project**. The real EPUB
parser extracts chapters, titles, protected objects and metadata; the preview then shows the
parsed structure before translation starts.

## Translate and resume

A project can translate, review and export independently. Multiple projects can run concurrently;
a second task for the same project waits for that project's writer lock instead of writing at the
same time. Use **Pause** to stop at a safe checkpoint. **Resume** continues from persistent state
and reuses the task's original glossary snapshot. Failed or cancelled runs keep every translation,
glossary extraction and usage record already committed.

## Review and Autofix

Whole-book Review works on a shadow translation and reports issues with stable locations,
evidence and publication information. Review Autofix publishes only after the configured index is
written and verified; failure leaves saved chapters unchanged. You can inspect issues, evidence
and applied fixes from the project Review page.

## Reader, editing and export

Chapter contents show source and translated paragraphs in reading order. Paragraph editing saves
through project-scoped writes, and chapter windows refresh incrementally. Export produces an EPUB
package that preserves internal HTML, CSS, images, fonts, navigation, links and annotations from
the original book. Bilingual editions can use either target-first or source-first presentation.

## Logs and diagnostics

Each project has an event log, task progress and token usage. Desktop diagnostics show local
startup and error information without including API keys. Model requests and usage records are
shown separately for each operation and route.
