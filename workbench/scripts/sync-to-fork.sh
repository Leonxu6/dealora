#!/usr/bin/env bash
# Put this folder's workbench into the full desktop checkout it is developed in, as uncommitted
# changes there (the reverse of sync-from-fork.sh). Use it to pick up workbench changes made in
# this repository, for example from a pull request.
#
#   workbench/scripts/sync-to-fork.sh ~/code/hermes-agent
#
# The checkout must have no uncommitted changes and be based on the commit in workbench/HERMES_REF.
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
REF="$(awk 'NF { print $1; exit }' "$HERE/HERMES_REF")"
FORK="${1:?usage: sync-to-fork.sh <desktop checkout>}"

die() { printf '\033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }

[ -z "$(git -C "$FORK" status --porcelain --untracked-files=no)" ] || die "$FORK has uncommitted changes"
git -C "$FORK" merge-base --is-ancestor "$REF" HEAD || die "$FORK is not based on ${REF:0:10} (workbench/HERMES_REF)"

# Back to upstream for every file the checkout's branch touches, then lay this folder over it.
git -C "$FORK" diff --no-renames --name-status "$REF" HEAD -- apps/desktop | while IFS=$'\t' read -r status path; do
  case "$status" in
    A) rm -f "$FORK/$path" ;;
    M) git -C "$FORK" show "$REF:$path" > "$FORK/$path" ;;
  esac
done
cp -R "$HERE/src/." "$FORK/apps/desktop/src/"
for p in "$HERE"/patches/*.patch; do
  git -C "$FORK" apply --whitespace=nowarn "$p" || die "patch did not apply: $p"
done
git -C "$FORK" status --short | head -40
