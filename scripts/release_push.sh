#!/usr/bin/env bash
# Atomically push the release commit and its tag (both or nothing; rejected
# if the branch moved meanwhile). Used by `task release-push` and by CI.
#
# Env:
#   BRANCH  override the branch to push (detached HEAD in CI)

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

BRANCH="${BRANCH:-$(git rev-parse --abbrev-ref HEAD)}"
tag="$(git describe --tags --exact-match HEAD)"

echo ">>> git push --atomic origin HEAD:refs/heads/$BRANCH refs/tags/$tag"
git push --atomic origin "HEAD:refs/heads/$BRANCH" "refs/tags/$tag"
