#!/usr/bin/env bash
# Validate the PyPI API token in UV_PUBLISH_TOKEN before publishing.

set -euo pipefail

if [[ -z "${UV_PUBLISH_TOKEN:-}" ]]; then
  echo "error: UV_PUBLISH_TOKEN is empty (export a PyPI API token;" \
    "in CI map the PYPI_TOKEN secret to it)" >&2
  exit 1
fi

case "$UV_PUBLISH_TOKEN" in
  pypi-*) ;;
  *)
    echo "error: UV_PUBLISH_TOKEN must be a PyPI API token starting with" \
      "'pypi-' (https://pypi.org/manage/account/token/, not TestPyPI)" >&2
    exit 1
    ;;
esac
