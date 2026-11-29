#!/usr/bin/env bash
# Bootstrap mise-pinned tools and the project in-project .venv.
# Installs uv dependency groups needed for local `task test` (dev + docs).

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if ! command -v mise >/dev/null 2>&1; then
  echo "error: mise not found on PATH. Activate mise first:" >&2
  echo "  eval \"\$(mise activate bash)\"   # or: eval \"\$(mise activate zsh)\"" >&2
  echo "See docs/content/about/setup.md" >&2
  exit 1
fi

echo "Installing mise tools …"
mise install

echo "Installing project deps (dev + docs) into .venv …"
LOCKED=false bash "$ROOT_DIR/scripts/sync_deps.sh"

echo "Setup complete. Next: task test_pytest"
