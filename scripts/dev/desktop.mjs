// Local-only Windows x64 launch/build orchestration. No system Python or services at runtime.
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const build = process.argv[2] === 'build';
const args = process.argv.slice(3);
const env = { ...process.env };
const pathKey = Object.keys(env).find(name => name.toLowerCase() === 'path') || 'PATH';

// A workspace-local Rust toolchain is optional; never change global defaults.
if (!env.RUSTUP_HOME && existsSync(path.join(root, '.scratch/rustup/toolchains'))) {
  env.RUSTUP_HOME = path.join(root, '.scratch/rustup');
  env.CARGO_HOME = path.join(root, '.scratch/cargo');
}
const localCargoBin = path.join(root, '.scratch/cargo/bin');
if (!env.CARGO_HOME && existsSync(localCargoBin)) env.CARGO_HOME = path.join(root, '.scratch/cargo');
// Nested pnpm scripts on Windows need the workspace bins even when pnpm itself was
// started through its package-manager shim rather than a shell.
const localBins = [
  localCargoBin,
  path.join(root, 'apps/desktop/frontend/node_modules/.bin'),
  path.join(root, 'node_modules/.bin'),
].filter(directory => existsSync(directory));
for (const directory of localBins.reverse()) {
  if (!`${env[pathKey] || ''}`.split(path.delimiter).includes(directory)) {
    env[pathKey] = `${directory}${path.delimiter}${env[pathKey] || ''}`;
  }
}

function run(command, parameters, cwd = root, commandEnv = env) {
  let shell = false;
  if (command === 'pnpm' && commandEnv.npm_execpath) {
    if (/\.[cm]?js$/i.test(commandEnv.npm_execpath)) {
      parameters = [commandEnv.npm_execpath, ...parameters];
      command = process.execPath;
    } else {
      // Standalone pnpm binaries may have no extension (for example, Linux ELF).
      command = commandEnv.npm_execpath;
    }
  } else if (command === 'pnpm' && process.platform === 'win32') {
    // pnpm may exist only as a .cmd shim when invoked without npm_execpath.
    shell = true;
  }
  const result = spawnSync(command, parameters, { cwd, env: commandEnv, stdio: 'inherit', shell });
  if (result.error) {
    console.error(result.error.message);
    process.exit(1);
  }
  if (result.status !== 0) process.exit(result.status ?? 1);
}

function installedDesktopVersion(python) {
  const result = spawnSync(python, ['-I', '-c', [
    'from importlib.metadata import PackageNotFoundError, version',
    'try:',
    '    print(version("wenyi-desktop"))',
    'except PackageNotFoundError:',
    '    pass',
  ].join('\n')], { cwd: root, env, encoding: 'utf8' });
  if (result.status !== 0) throw new Error('Could not read version metadata from the workspace Python.');
  return result.stdout.trim();
}

function workspacePython(expected) {
  const venv = path.join(root, '.venv');
  const python = path.join(venv, process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  if (!existsSync(python)) {
    throw new Error('Install Desktop dependencies with uv sync --locked --all-packages --group dev first.');
  }
  if (installedDesktopVersion(python) !== expected) {
    run('uv', [
      'sync', '--inexact', '--locked', '--all-packages', '--group', 'dev',
      '--reinstall-package', 'wenyi-desktop', '--python', python,
    ], root, { ...env, UV_PROJECT_ENVIRONMENT: venv });
    if (installedDesktopVersion(python) !== expected) {
      throw new Error('Workspace Python still has a different Desktop version after refresh.');
    }
  }
  return python;
}

const identity = spawnSync('uv', [
  'run', '--no-project', '--with', 'hatch-vcs', 'python', 'scripts/release/release_version.py',
], { cwd: root, env, encoding: 'utf8' });
if (identity.error) throw identity.error;
if (identity.status !== 0) {
  console.error(identity.stderr);
  process.exit(identity.status ?? 1);
}
const version = JSON.parse(identity.stdout);
if (build) {
  const status = spawnSync('git', ['status', '--porcelain', '--untracked-files=normal'], {
    cwd: root,
    env,
    encoding: 'utf8',
  });
  if (status.error) throw status.error;
  if (status.status !== 0 || status.stdout.trim()) {
    console.error('Release build requires a clean working tree; commit or remove local changes first.');
    process.exit(1);
  }
  const tag = spawnSync('git', ['describe', '--tags', '--exact-match', 'HEAD'], {
    cwd: root,
    env,
    encoding: 'utf8',
  });
  if (tag.status !== 0 || !tag.stdout.trim()) {
    console.error('Release build requires an exact version tag at HEAD so artifacts have a unique identity.');
    process.exit(1);
  }
}
env.WENYI_DESKTOP_VERSION = version.version;
env.WENYI_BUILD_PYTHON_VERSION = version.python;
const versionConfig = JSON.stringify({
  version: version.version,
  bundle: { useLocalToolsDir: true },
});
env.TAURI_CONFIG = versionConfig;
if (!build && !env.WENYI_DESKTOP_PYTHON) env.WENYI_DESKTOP_PYTHON = workspacePython(version.python);
console.log(`Wenyi Personal ${version.version} (Python ${version.python})`);
run('pnpm', ['-C', 'apps/desktop/frontend', 'build']);
if (build) {
  run('uv', ['run', '--no-project', 'python', 'scripts/dev/desktop_sidecar.py']);
  // pnpm 9 exec changes cwd to the nearest package root, outside the native project.
  const tauriCli = createRequire(import.meta.url).resolve('@tauri-apps/cli/tauri.js');
  run(process.execPath, [tauriCli, 'build',
    '--config', path.join(root, 'apps/desktop/tauri.bundle.conf.json'),
    '--config', versionConfig, ...args], path.join(root, 'apps/desktop'));
  // Inspect the freshly built executable after the native build, not a stale target file.
  run('uv', ['run', '--no-project', 'python', 'scripts/dev/desktop_pe.py', path.join('target/release/wenyi-desktop.exe')]);
} else {
  run('cargo', ['run', '--locked', '--manifest-path', 'apps/desktop/Cargo.toml', '--', ...args]);
}
