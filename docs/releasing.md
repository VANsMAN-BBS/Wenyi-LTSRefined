# Release notes and process

Wenyi Personal is released as a Windows x64 NSIS installer. There is no automatic updater and no
automatic database backup. A release consists of:

- the NSIS installer (`Wenyi Personal_<version>_x64-setup.exe`);
- a checksum file;
- the matching repository tag and GitHub release notes.

## Before tagging

1. Ensure the working tree contains only reviewed product files (no local databases, books,
   credentials, build outputs, caches or private audit reports).
2. Run the Python tests, Ruff checks, frontend typecheck/build, boundary tests, Playwright E2E and
   Rust checks.
3. Commit the reviewed source, create the version tag on that commit, then build the installer
   with `pnpm desktop:build --bundles nsis`. Release builds require a clean working tree and an
   exact tag at `HEAD`; the tag-derived version is used for the application, sidecar, installer
   filename and release assets. Prerelease tags such as `v1.12.0-beta.1` publish prereleases.
4. Inspect `desktop_pe.py`, sidecar verification output and the installer in a clean Windows user
   profile: install, launch, import an EPUB, translate with a configured provider, pause/resume,
   review, export and uninstall while checking that the selected data directory is preserved.
5. Publish the installer, SHA-256 checksum and SBOM to the matching GitHub Release. Do not reuse
   a published version tag for a different build and do not overwrite published assets silently.

Release builds are unsigned unless signing credentials are supplied by the release operator. The
manual installer upgrade path overwrites program files while leaving user data outside the
program folder.
