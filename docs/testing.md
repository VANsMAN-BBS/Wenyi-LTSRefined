# Testing

All automated tests are offline and deterministic. They use `FakeClient` and temporary directories
and do not require API keys, PostgreSQL, Redis, Docker or network access.

## Python

From the repository root:

```powershell
uv sync --locked --all-packages --group dev
uv run --no-sync pytest -q -n auto
```

Coverage areas include EPUB ingest/export and native markup, translation batches and resume,
annotation alignment, Review/Autofix, glossary libraries and task pins, SQLite storage and project
locks, Desktop catalog/credentials/paths, local HTTP routes and frontend contract schemas.

Some tests build synthetic project fixtures from short text through a test-only adapter; the
production parser accepts EPUB only. New tests should use the EPUB fixture helper in
`apps/desktop/backend/tests` or create an EPUB directly.

## Frontend

```powershell
pnpm -C apps/desktop/frontend typecheck
pnpm -C apps/desktop/frontend build
pnpm -C apps/desktop/frontend typecheck:tests
pnpm test:frontend-boundaries
cd apps/desktop/frontend
pnpm test:e2e
```

If the default Playwright browser cache is not writable, set `PLAYWRIGHT_BROWSERS_PATH` to a
writable cache inside the checkout or a lab directory before running Playwright.

## Packaging checks

```powershell
pnpm desktop:build --bundles nsis
uv run --no-project python scripts/dev/desktop_pe.py target/release/wenyi-desktop.exe
```

The sidecar build itself performs metadata, license, native-extension, handshake, offline EPUB
parse/preview, shutdown and startup-failure checks. The installer should also be installed into a
disposable Windows profile for end-to-end verification before release.
