# Wenyi Personal

Wenyi Personal is a Windows x64 desktop application for translating and reviewing long-form EPUB
books. It runs locally with SQLite and a bundled Python engine, supports multiple model providers
and routes, and keeps each book's translation state separate from the shared glossary catalog.

## Download and install

Official Windows x64 builds are published from
[VANsMAN-BBS/Wenyi-LTSRefined](https://github.com/VANsMAN-BBS/Wenyi-LTSRefined). Run the NSIS
installer (`*_x64-setup.exe`). The installer lets you choose the program folder, installs the
WebView2 bootstrapper if needed, and can be installed for the current user without administrator
rights. A separate data directory can be selected when starting the app with `--data-dir`.

See [docs/installation.md](docs/installation.md) and [docs/upgrade.md](docs/upgrade.md).

## What it does

- Imports EPUB books, parses chapters, displays source/translation text and lets you read and
  edit the translated result in the project workspace.
- Translates batches with concurrent multi-project support, pause/resume, failure recovery and
  optional precision generation.
- Runs whole-book Review and an explicitly enabled Review Autofix step; publishes results only
  through the autofix index and keeps saved translations on failures.
- Manages an independent shared glossary catalog and per-project glossary links; every running
  task pins an immutable glossary snapshot and resumes from the original pin.
- Logs task progress, provider calls, token usage and diagnostics.
- Exports the edited translation as an EPUB, preserving the source package's HTML/CSS, images,
  fonts, navigation and annotation resources.

Wenyi Personal supports EPUB only. It does not include CLI, Web server, Docker, PostgreSQL/Redis,
Anki export, standalone PDF/DOCX/FB2/TXT/Markdown/HTML processing, automatic updates or automatic
database backups.

## Documentation

- [Installation](docs/installation.md)
- [Upgrading and uninstalling](docs/upgrade.md)
- [Using Wenyi Personal](docs/usage.md)
- [Data directories and safety](docs/data-directory.md)
- [Providers and models](docs/providers.md)
- [Glossary libraries](docs/glossary.md)
- [Architecture](docs/architecture.md)
- [Development](docs/development.md)
- [Windows build](docs/windows-build.md)
- [Testing](docs/testing.md)
- [Release notes](docs/releasing.md) and [CHANGELOG.md](CHANGELOG.md)

## Development quick start

Requirements: Windows 10/11 x64, Python 3.10+ (3.12 recommended), Node.js 26.13+, pnpm 9.15.9,
Rust 1.89+ and a Windows C toolchain (MSVC Build Tools and Windows SDK, or a configured GNU target),
and WebView2 Runtime. NSIS is downloaded and cached under `target/.tauri` by Tauri when building the
installer.

```powershell
uv sync --locked --all-packages --group dev
pnpm install --frozen-lockfile
pnpm desktop:build --bundles nsis
```

See [docs/windows-build.md](docs/windows-build.md) for details and the generated installer path.

## License

GPL-3.0-only. See [LICENSE](LICENSE) and third-party notices in
[packages/core/THIRD_PARTY_NOTICES.md](packages/core/THIRD_PARTY_NOTICES.md).
