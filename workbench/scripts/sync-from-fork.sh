#!/usr/bin/env bash
# Copy the workbench out of the full desktop checkout it is developed in (a branch on top of the
# commit in workbench/HERMES_REF) into this folder:
#   - files the branch adds under apps/desktop/src  →  workbench/src/
#   - its changes to upstream files                 →  workbench/patches/hermes-desktop.patch
#
#   workbench/scripts/sync-from-fork.sh ~/code/hermes-agent            # the checked-out commit
#   workbench/scripts/sync-from-fork.sh ~/code/hermes-agent dealora    # a branch or commit
#
# Only committed work is copied. The branch may add or change files under apps/desktop only. The
# patch is written with 10-character object names, so it does not change when the checkout grows.
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
REF="$(awk 'NF { print $1; exit }' "$HERE/HERMES_REF")"
FORK="${1:?usage: sync-from-fork.sh <desktop checkout> [branch or commit]}"
TIP="${2:-HEAD}"

die() { printf '\033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }

git -C "$FORK" merge-base --is-ancestor "$REF" "$TIP" || die "$TIP is not based on ${REF:0:10} (workbench/HERMES_REF)"
CHANGES="$(git -C "$FORK" diff --no-renames --name-status "$REF" "$TIP")"
ODD="$(printf '%s\n' "$CHANGES" | awk -F'\t' 'NF && !(($1 == "A" && $2 ~ /^apps\/desktop\/src\//) || ($1 == "M" && $2 ~ /^apps\/desktop\//))')"
[ -z "$ODD" ] || die "only new files under apps/desktop/src and changes under apps/desktop can be carried:
$ODD"

rm -rf "$HERE/src" "$HERE/patches"
mkdir -p "$HERE/src" "$HERE/patches"
printf '%s\n' "$CHANGES" | awk -F'\t' '$1 == "A" { print $2 }' | while IFS= read -r path; do
  dest="$HERE/src/${path#apps/desktop/src/}"
  mkdir -p "$(dirname "$dest")"
  git -C "$FORK" show "$TIP:$path" > "$dest"
done
printf '%s\n' "$CHANGES" | awk -F'\t' '$1 == "M" { print $2 }' \
  | xargs git -C "$FORK" diff --no-renames --no-color --no-ext-diff --abbrev=10 "$REF" "$TIP" -- > "$HERE/patches/hermes-desktop.patch"

added="$(printf '%s\n' "$CHANGES" | awk -F'\t' '$1 == "A"' | wc -l | tr -d ' ')"
changed="$(printf '%s\n' "$CHANGES" | awk -F'\t' '$1 == "M"' | wc -l | tr -d ' ')"
printf '\033[36m→\033[0m %s new files in workbench/src, %s upstream files in the patch\n' "$added" "$changed"
git -C "$HERE/.." status --short -- workbench | head -40
