#!/usr/bin/env bash
# Print a markdown summary of the release commit just created by
# release_bump.sh. CI appends it to $GITHUB_STEP_SUMMARY.
#
# Env:
#   DRY_RUN  true: title says nothing is pushed/published (default false)

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

DRY_RUN="${DRY_RUN:-false}"
tag="$(git describe --tags --exact-match HEAD)"
branch="${BRANCH:-$(git rev-parse --abbrev-ref HEAD)}"

if [[ "$DRY_RUN" == true ]]; then
  echo "## Dry run: $tag (not pushed, not published)"
else
  echo "## Release $tag"
fi
echo
echo "Branch: \`$branch\` · Commit: \`$(git log -1 --format=%s)\`"
echo
echo "### Changelog"
echo
changelog_diff="$(git show --format= HEAD -- CHANGELOG.md)"
if [[ -n "$changelog_diff" ]]; then
  echo '```diff'
  echo "$changelog_diff"
  echo '```'
else
  echo "Not generated: CHANGELOG.md has an \`## Unreleased\` section."
fi
echo
echo "### Package"
echo
for f in dist/release/*; do
  [[ -e "$f" ]] && echo "- ${f##*/}"
done
