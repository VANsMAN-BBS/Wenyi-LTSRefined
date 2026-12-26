# Windows x64 build

The single build entry point builds the Desktop frontend, isolated Python sidecar, Rust Tauri
binary and NSIS installer:

```powershell
pnpm desktop:build --bundles nsis
```

`scripts/dev/desktop.mjs` resolves the tag/hatch-vcs version, builds the frontend, runs
`scripts/dev/desktop_sidecar.py` in an isolated temporary `uv` environment, verifies the sidecar
bundle and protocol smoke test, then invokes the Tauri CLI. Installer builds refuse a dirty
working tree or a commit without an exact tag so one version identity cannot map to different
sources. Tauri caches NSIS under `target/.tauri` because `apps/desktop/tauri.bundle.conf.json`
enables `useLocalToolsDir`.

Output:

```text
target/release/wenyi-desktop.exe
target/release/bundle/nsis/Wenyi Personal_<version>_x64-setup.exe
apps/desktop/sidecar/wenyi-engine/   (staged sidecar resources; build output)
```

The sidecar build compiles `packages/core/rust` through `packages/core/hatch_build.py` and installs
PyInstaller into the isolated build environment. The bundled engine contains the native EPUB
extension, third-party notices, license files and tiktoken vocabulary. It does not bundle any
PostgreSQL, Redis, CLI or Web API packages.

If the build machine has a workspace-local Rust toolchain under `.scratch/cargo/bin` and
`.scratch/rustup/toolchains`, `scripts/dev/desktop.mjs` uses it without changing the caller's
global Rust settings. A normal user-level `rustup` installation is also supported.

## Optional verification

```powershell
uv run --no-project python scripts/dev/desktop_pe.py target/release/wenyi-desktop.exe
uv run --no-project python scripts/dev/desktop_installer_smoke.py
```

The installer smoke script exercises isolated install locations, user-data preservation and
uninstall behavior when run on a disposable Windows profile.
