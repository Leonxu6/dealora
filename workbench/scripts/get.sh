#!/usr/bin/env bash
# Put the workbench (the boss's web app) in workbench/dist, where `dealora start` serves it from.
#
#   workbench/scripts/get.sh            # the right bundle for this checkout
#   workbench/scripts/get.sh --build    # build it from source (see build.sh)
#
# When this checkout's workbench is a release's (nothing under workbench/ changed since the
# release tag), that release's prebuilt bundle is downloaded; otherwise it is built from source,
# which needs Node.js 26 and pnpm. A bundle already in place for the same release is kept.
#
# Environment: DEALORA_VERSION (the release this checkout is, for a shallow clone where git cannot
# tell), DEALORA_WORKBENCH_TARBALL (a bundle to use instead: a path or a URL).
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(dirname "$HERE")"
OUT="$HERE/dist"
NEW="$HERE/.dist-new"
STAMP="$HERE/.dist-version"         # which release the bundle in dist is ("source" when built here)
GITHUB_REPO="Leonxu6/dealora"

say() { printf '\033[36m→\033[0m %s\n' "$*"; }

build=0
case "${1:-}" in
  --build) build=1 ;;
  -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  "") ;;
  *) echo "unknown option: $1" >&2; exit 2 ;;
esac

# The release whose bundle is this checkout's workbench, if there is one.
release="${DEALORA_VERSION:-}"
if [ -z "$release" ]; then
  tag="$(git -C "$REPO" describe --tags --abbrev=0 --match 'v[0-9]*' 2>/dev/null || true)"
  if [ -n "$tag" ] && git -C "$REPO" diff --quiet "$tag" -- workbench 2>/dev/null; then release="$tag"; fi
fi
[ "$release" != main ] || release=""
have="$(cat "$STAMP" 2>/dev/null || true)"

tarball="${DEALORA_WORKBENCH_TARBALL:-}"
if [ "$build" = 0 ] && [ -z "$tarball" ]; then
  if [ -f "$OUT/index.html" ] && { [ -z "$release" ] || [ "$have" = "$release" ]; }; then
    say "workbench: in place (${have:-built here})"
    exit 0
  fi
  [ -z "$release" ] || tarball="https://github.com/$GITHUB_REPO/releases/download/$release/dealora-workbench-$release.tar.gz"
fi

if [ "$build" = 0 ] && [ -n "$tarball" ]; then
  say "downloading the workbench${release:+ of $release}"
  rm -rf "$NEW" && mkdir -p "$NEW"
  if [ -f "$tarball" ]; then
    tar -xzf "$tarball" -C "$NEW" || true
  else
    curl -fsSL "$tarball" | tar -xz -C "$NEW" || true
  fi
  if [ -f "$NEW/index.html" ]; then
    rm -rf "$OUT" && mv "$NEW" "$OUT"
    echo "${release:-$tarball}" > "$STAMP"
    say "workbench: $OUT"
    exit 0
  fi
  rm -rf "$NEW"
  say "no workbench bundle at $tarball: building it from source instead"
fi

bash "$HERE/scripts/build.sh"
echo source > "$STAMP"
