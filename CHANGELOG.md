# Changelog

## Unreleased

- Finalize the Windows x64 desktop-only product: remove CLI, Web API, PostgreSQL/Redis, Docker,
  public SDK release workflows, non-EPUB standalone formats, Anki export, automatic updates and
  automatic backups.
- Keep EPUB import/export, HTML/CSS/image/font/navigation preservation, multi-provider model
  routing, multi-project concurrency, Review/Autofix and independent shared glossary libraries.
- Preserve task glossary pins on resume and keep task-extracted terms in a task-scoped overlay.
- Use SQLite application catalog, per-project state databases and project OS writer locks with
  crash recovery.
- Build a bundled Python sidecar and NSIS installer from the repository Windows build entry point.
