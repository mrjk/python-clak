#!/usr/bin/env bash
# Check that the Python matrix in .github/workflows/ci.yml matches the
# default matrix of scripts/run_python_matrix.sh (single source of truth:
# the script; GitHub needs its own copy in YAML).

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

script_versions="$(sed -n 's/^DEFAULT_MATRIX="\(.*\)"/\1/p' scripts/run_python_matrix.sh)"
ci_versions="$(grep -E '^\s*python-version:' .github/workflows/ci.yml |
  grep -oE '[0-9]+\.[0-9]+' | tr '\n' ' ' | sed 's/ $//')"

if [[ "$script_versions" != "$ci_versions" ]]; then
  echo "error: Python matrix mismatch" >&2
  echo "  run_python_matrix.sh: $script_versions" >&2
  echo "  ci.yml:               $ci_versions" >&2
  exit 1
fi
echo "Python matrix in sync: $script_versions"
