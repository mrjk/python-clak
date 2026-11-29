#!/usr/bin/env bash
# Check release preconditions, then bump version + changelog, commit and tag
# (local only, nothing is pushed). Used by `task release-bump` and by CI.
#
# Env:
#   KIND        stable | prerelease (default: detected from branch:
#               main/master -> stable, anything else -> prerelease)
#   PRERELEASE  alpha | beta | rc (default alpha, prerelease only)
#   INCREMENT   auto | PATCH | MINOR | MAJOR (default auto)
#   DRY_RUN     true: an '## Unreleased' section only warns and the bump
#               skips --changelog (default false)
#   CHECK_ONLY  true: only run the checks, do not bump
#   BRANCH      override the current branch (detached HEAD in CI)

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

BRANCH="${BRANCH:-$(git rev-parse --abbrev-ref HEAD)}"
PRERELEASE="${PRERELEASE:-alpha}"
INCREMENT="${INCREMENT:-auto}"
DRY_RUN="${DRY_RUN:-false}"
CHECK_ONLY="${CHECK_ONLY:-false}"

case "$BRANCH" in
  main | master) detected=stable ;;
  *) detected=prerelease ;;
esac
KIND="${KIND:-$detected}"

case "$KIND" in
  stable)
    if [[ "$detected" != stable ]]; then
      echo "error: stable releases must be made from main/master, not '$BRANCH'" >&2
      exit 1
    fi
    ;;
  prerelease)
    if [[ "$detected" == stable ]]; then
      echo "error: pre-releases cannot be made from '$BRANCH' (use develop)" >&2
      exit 1
    fi
    ;;
  *)
    echo "error: KIND must be stable or prerelease, got '$KIND'" >&2
    exit 1
    ;;
esac

changelog=true
if grep -q '^## Unreleased' CHANGELOG.md; then
  msg="CHANGELOG.md has an '## Unreleased' section."
  msg+=" cz bump --changelog would replace it: rename it to the release"
  msg+=" version and bump without --changelog (see release docs)."
  if [[ "$DRY_RUN" != true ]]; then
    echo "error: $msg" >&2
    exit 1
  fi
  echo "warning: $msg Dry run: bumping without --changelog." >&2
  changelog=false
fi

if [[ "$CHECK_ONLY" == true ]]; then
  echo "release checks OK (kind=$KIND, branch=$BRANCH)"
  exit 0
fi

args=(--yes)
[[ "$changelog" == true ]] && args+=(--changelog)
[[ "$KIND" == prerelease ]] && args+=(--prerelease "$PRERELEASE")
[[ "$INCREMENT" != auto ]] && args+=(--increment "$INCREMENT")

echo ">>> cz bump ${args[*]}"
uv run cz bump "${args[@]}"
