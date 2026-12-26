# Contributing

Wenyi Personal targets Windows x64 and EPUB projects only. Contributions should preserve the
existing data model, project locks, task glossary pins, Review/Autofix safety and slim API
contracts.

## Development workflow

1. Create a branch from `main` and make a focused change.
2. Run the relevant Python tests plus `ruff check` and `ruff format --check`.
3. Run Desktop frontend `typecheck`, `build`, boundary tests and Playwright tests when UI or routes
   change.
4. For packaging changes, build the installer with `pnpm desktop:build --bundles nsis` and report
   the produced artifact and verification results.
5. Never commit API keys, credentials, local databases, EPUB books, build outputs, browser caches,
   local path dumps or internal audit reports.

See [docs/development.md](docs/development.md), [docs/windows-build.md](docs/windows-build.md) and
[docs/testing.md](docs/testing.md). By contributing you agree that your changes are licensed under
GPL-3.0-only.
