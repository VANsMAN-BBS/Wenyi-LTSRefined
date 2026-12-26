# Release notes and process

Wenyi Desktop is released as a Windows x64 NSIS installer. There is no automatic updater and no
automatic database backup. A release consists of:

- the NSIS installer (`Wenyi Desktop_<version>_x64-setup.exe`);
- a checksum file;
- the matching repository tag and GitHub release notes.

## Before tagging

1. Ensure the working tree contains only reviewed product files (no local databases, books,
   credentials, build outputs, caches or private audit reports).
2. Run the Python tests, Ruff checks, frontend typecheck/build, boundary tests, Playwright E2E and
   Rust checks.
3. Build the installer with `pnpm desktop:build --bundles nsis`.
4. Inspect `desktop_pe.py`, sidecar verification output and the installer in a clean Windows user
   profile: install, launch, import an EPUB, translate with a configured provider, pause/resume,
   review, export and uninstall while checking that the selected data directory is preserved.
5. Tag the reviewed commit and publish the installer and checksums to GitHub Releases.

Release builds are unsigned unless signing credentials are supplied by the release operator. The
manual installer upgrade path overwrites program files while leaving user data outside the
program folder.
