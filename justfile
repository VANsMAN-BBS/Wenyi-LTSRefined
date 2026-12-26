# Wenyi Windows desktop development entry points.
set windows-shell := ["powershell.exe", "-NoProfile", "-Command"]

# List the available recipes.
default:
    @just --list

# Install Python and Node workspace dependencies.
setup:
    uv sync --locked --all-packages --group dev
    pnpm install --frozen-lockfile

# Run Python tests; pass paths to narrow the run.
test *paths:
    uv run --no-sync pytest -q -n auto {{ paths }}

# Typecheck and build the Desktop frontend.
frontend:
    pnpm -C apps/desktop/frontend typecheck
    pnpm -C apps/desktop/frontend build

# Build the Windows x64 sidecar and NSIS installer.
installer:
    pnpm desktop:build --bundles nsis

# Lint the Python packages with Ruff.
lint:
    uv run --no-sync ruff check packages/core packages/backend apps/desktop/backend scripts

# Format the Python packages with Ruff.
fmt:
    uv run --no-sync ruff format packages/core packages/backend apps/desktop/backend scripts
