# Development

## Repository layout

| Path | Role |
| --- | --- |
| `packages/core` | EPUB engine: ingest, translation, annotation, Review, Autofix, glossary, SQLite storage and native Rust EPUB helpers |
| `packages/backend` | Shared local HTTP contract, routes, project/GLossary services and execution bindings |
| `apps/desktop/backend` | Desktop sidecar: local catalog, credentials, project locations, runtime and loopback HTTP server |
| `apps/desktop/frontend` | Windows Tauri/WebView frontend entry points and platform adapters |
| `apps/desktop/src` | Rust Tauri shell, native dialogs, WebView2 and sidecar lifecycle |
| `packages/ui` | Shared React interface and platform contracts |
| `packages/shared-schema` | Typed local API and Desktop IPC contracts |
| `scripts` | Build, packaging, schema and verification helpers |

The product is Windows x64 only. There is no CLI package, Web application, PostgreSQL/Redis adapter,
Docker deployment, public SDK distribution, Anki integration, auto-updater or automatic backup
service.

## Environment

Install Python 3.12, Node.js 26.13+, pnpm 9.15.9, Rust 1.89+ and WebView2 Runtime on Windows x64.
A Windows C toolchain is required for Rust/PyO3; MSVC Build Tools and Windows SDK are the standard
choice. A GNU Rust target with UCRT64 toolchain also builds the current source but MSVC is
recommended for release builds. Tauri downloads NSIS into `target/.tauri` when building installers.

```powershell
uv sync --locked --all-packages --group dev
pnpm install --frozen-lockfile
```

## Daily checks

```powershell
uv run --no-sync ruff check packages/core packages/backend apps/desktop/backend scripts
uv run --no-sync ruff format --check packages/core packages/backend apps/desktop/backend scripts
uv run --no-sync pytest -q -n auto
pnpm -C apps/desktop/frontend typecheck
pnpm -C apps/desktop/frontend build
pnpm test:frontend-boundaries
cd apps/desktop/frontend; pnpm test:e2e
cargo check --locked --manifest-path apps/desktop/Cargo.toml
```

The frontend Playwright suite runs against the Desktop frontend. Unit and HTTP tests use
deterministic FakeClient providers and temporary directories; they never call real providers or
touch original books. See [testing.md](testing.md).

## Contracts

The shared FastAPI schema and Desktop-only schema are generated from the Python routers:

```powershell
pnpm gen:schema
pnpm check:schema
```

Run schema generation after changing request/response models or Desktop routes. Keep provider
implementations behind the existing registry in `packages/core/wenyi_core/llm/registry.py`.

## Coding rules

- Keep EPUB-only behavior at imports, API schemas, UI and docs. Do not add another document
  importer or exporter.
- Keep state writes inside the owning storage lock and preserve atomic manifest publication.
- Preserve task glossary pins, project lock semantics, lenient recovery of committed data and
  Review slim response contracts.
- User-facing text and generated summaries follow the active target language; code, comments,
  docstrings and default CLI-free messages are English.
