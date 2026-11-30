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
# The release's section: from its heading to the next version heading
section="$(awk -v h="## $tag " '
  index($0, h) == 1 { found = 1; print; next }
  found && /^## / { exit }
  found { print }
' CHANGELOG.md)"
if [[ -n "$section" ]]; then
  echo "$section"
else
  echo "No \`## $tag\` section in CHANGELOG.md."
fi
echo
echo "### Package"
echo
for f in dist/release/*; do
  [[ -e "$f" ]] && echo "- ${f##*/}"
done
