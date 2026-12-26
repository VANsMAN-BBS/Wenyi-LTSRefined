# Changelog

## 1.12.0-beta.4 - 2026-12-26

### Fixed

- Release build order now inspects `target/release/wenyi-desktop.exe` after the Tauri build instead of before it, so fresh CI checkouts no longer fail because the target executable does not exist yet.

## 1.12.0-beta.3 - 2026-12-26

### Fixed

- Stabilized the idle-project polling Playwright test by returning successful empty mock responses for the shared and project glossary library endpoints; this removes a React Query 404 retry that raced the virtual clock (targeted repeat 100/100 passed).

## 1.12.0-beta.2 - 2026-12-26

### Fixed

- Task deadlines now interrupt active streaming reads and clipped non-streaming transport timeouts deterministically; retry waits and extra attempts are suppressed once the task deadline stops the request, including with retries disabled.
- The desktop import-boundary probe follows the installed desktop package version instead of a stale fixed version, and the timeout fault test warms its HTTP client before timing the short task budget.

## 1.12.0-beta.1 - 2026-12-26

### Added

- Unified global provider request policy in Settings → Advanced: layered connect/first-byte/first-token/stream-idle/total/task timeouts, task and HTTP request concurrency, bounded retries with backoff/jitter/Retry-After, optional per-provider overrides, and task-admission snapshots.
- OpenAI-compatible SSE streaming with reasoning/visible token timing, single non-stream fallback, strict protocol/completion validation, and credential-free per-attempt request traces in the Event log.
- Cross-process SQLite provider scheduler with monotonic fencing tokens, lease validation, heartbeat expiry handling and stale-holder rejection.

### Fixed

- Task timeouts now stop active streaming and non-streaming requests and prevent further requests.
- Cancelled waits no longer consume request budget or quota slots; closing a client aborts in-flight requests without retry waits or late success.
- Abnormal `finish_reason`, malformed SSE/JSON, timeout phase classification, and cancellation/retry boundaries are handled deterministically.
- Windows-only cleanup: removed unused Linux/macOS notification modules and unused frontend form/zod dependencies; updated vulnerable runtime dependencies.
- Release builds require a clean checkout with an exact tag, and Prerelease tags are published as GitHub Pre-releases without overwriting existing assets.

### Changed

- Finalize the Windows x64 EPUB-only Wenyi Personal product: no CLI, Web API, PostgreSQL/Redis, Docker, public SDK, non-EPUB standalone formats, Anki, automatic updates or automatic backups.
- Preserve EPUB import/export, HTML/CSS/image/navigation fidelity, multi-provider routing, multi-project concurrency, Review/Autofix, glossary snapshots and SQLite/WAL crash recovery.
- Use SQLite application catalog, per-project state databases and project writer locks with atomic checkpoints; isolate install/data roots from upstream Wenyi.

## Unreleased

- See `1.12.0-beta.4` above for the Stage 12–14 beta baseline.
