#!/usr/bin/env bash
# uv sync with the interpreter chosen by mise (honours PYTHON_VERSION).
# Extra args are passed to uv sync, e.g. --no-group docs.
# Set LOCKED=false to skip --locked.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

# rpds-py builds via PyO3; 3.14 is newer than PyO3 0.24's declared max (3.13)
export PYO3_USE_ABI3_FORWARD_COMPATIBILITY=1

args=()
[[ "${LOCKED:-true}" == true ]] && args+=(--locked)

uv sync "${args[@]}" --python "$(mise which python)" "$@"
