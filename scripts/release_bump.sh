#!/usr/bin/env bash
# Check release preconditions, then bump version + changelog, commit and tag
# (local only, nothing is pushed). Used by `task release-bump` and by CI.
#
# Env:
#   KIND        stable | prerelease (default: detected from branch:
#               main/master -> stable, anything else -> prerelease)
#   PRERELEASE  alpha | beta | rc (default alpha, prerelease only)
#   INCREMENT   auto | PATCH | MINOR | MAJOR (default auto)
#
# Changelog: a hand-written '## Unreleased' section is renamed to the new
# version heading; without one, `cz bump --changelog` generates the section
# from commits.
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

args=(--yes)
[[ "$KIND" == prerelease ]] && args+=(--prerelease "$PRERELEASE")
[[ "$INCREMENT" != auto ]] && args+=(--increment "$INCREMENT")

# A hand-written '## Unreleased' section is the release notes: promote it to
# the new version heading and bump without --changelog (which would replace
# it with entries generated from commits).
unreleased=false
grep -q '^## Unreleased' CHANGELOG.md && unreleased=true

if [[ "$CHECK_ONLY" == true ]]; then
  notes="generated from commits"
  [[ "$unreleased" == true ]] && notes="'## Unreleased' section promoted"
  echo "release checks OK (kind=$KIND, branch=$BRANCH, changelog: $notes)"
  exit 0
fi

if [[ "$unreleased" == true ]]; then
  if [[ -n "$(git status --porcelain --untracked-files=no -- CHANGELOG.md)" ]]; then
    echo "error: CHANGELOG.md has uncommitted changes" >&2
    exit 1
  fi
  next="$(uv run cz bump --get-next "${args[@]}")"
  heading="## v$next ($(date +%Y-%m-%d))"
  echo ">>> CHANGELOG.md: '## Unreleased' -> '$heading'"
  sed -i "0,/^## Unreleased.*\$/s//$heading/" CHANGELOG.md
  # cz bump commits with `git commit -a`: the edited CHANGELOG.md goes in
  # the bump commit
else
  args+=(--changelog)
fi

echo ">>> cz bump ${args[*]}"
if ! uv run cz bump "${args[@]}"; then
  [[ "$unreleased" == true ]] && git checkout -- CHANGELOG.md
  exit 1
fi
