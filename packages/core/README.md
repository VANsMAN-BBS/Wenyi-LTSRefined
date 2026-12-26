# Wenyi Core

EPUB translation engine used by Wenyi Personal. It provides EPUB ingestion and export,
terminology management, contextual translation, polishing, whole-book review, Review
Autofix, resumable SQLite state, and the native Rust EPUB helpers.

The engine supports EPUB only. It has no CLI, Web server, PostgreSQL, Redis, Docker,
automatic-updater, Anki, or non-EPUB format dependencies. The repository's product
documentation is in [docs](../../docs/architecture.md), [docs](../../docs/development.md)
and [docs](../../docs/windows-build.md).

Core is licensed under GPL-3.0-only. Native third-party notices are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
