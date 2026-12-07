#!/usr/bin/env bash
# Build the Dealora workbench: a static web bundle the gateway serves at http://127.0.0.1:9120/.
#
#   workbench/scripts/build.sh                 # fetch the pinned upstream desktop source, build
#   workbench/scripts/build.sh --test          # and then type-check it and run the product shell's tests
#   HERMES_SRC=~/code/hermes-agent workbench/scripts/build.sh   # clone from a local checkout instead
#
# What it does:
#   1. checks out the upstream desktop app at the commit in workbench/HERMES_REF
#      (sparse: only the parts the web build reads) into workbench/.build/hermes
#   2. lays the product shell (workbench/src) over apps/desktop/src and applies workbench/patches/*.patch
#   3. runs the upstream web build and copies the result to workbench/dist
#   4. with --test: the upstream type check and the product shell's tests, on the same source
#
# Needs git, Node.js 26+ and the pnpm version the upstream lockfile pins (12.x). If they are not on
# PATH it looks in the agent runtime's tool folder ($HERMES_HOME/tools), and installs a private pnpm
# with npm as a last resort.
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
REF="$(awk 'NF { print $1; exit }' "$HERE/HERMES_REF")"
BUILD="$HERE/.build"
SRC="$BUILD/hermes"
OUT="$HERE/dist"
UPSTREAM="${HERMES_SRC:-https://github.com/NousResearch/hermes-agent.git}"

say() { printf '\033[36m→\033[0m %s\n' "$*"; }
die() { printf '\033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }

TEST=0
case "${1:-}" in
  --test) TEST=1 ;;
  "") ;;
  *) die "unknown option: $1" ;;
esac

tool_dirs() {
  local h
  for h in "${HERMES_HOME:-}" "$HOME/.dealora/hermes" "$HOME/.hermes"; do
    [ -n "$h" ] && [ -d "$h/tools" ] && printf '%s\n' "$h/tools"
  done
}

node_ok() { "$1" -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 26 ? 0 : 1)' 2>/dev/null; }

find_node() {
  local n d
  if n="$(command -v node 2>/dev/null)" && node_ok "$n"; then dirname "$n"; return; fi
  while read -r d; do
    for n in "$d"/node-*/bin/node; do
      [ -x "$n" ] && node_ok "$n" && { dirname "$n"; return; }
    done
  done < <(tool_dirs)
  return 1
}

find_pnpm() {  # $1 = wanted version
  local p d
  if p="$(command -v pnpm 2>/dev/null)" && [ "$("$p" --version 2>/dev/null)" = "$1" ]; then dirname "$p"; return; fi
  while read -r d; do
    for p in "$d"/pnpm-"$1"-*/pnpm "$d"/pnpm-"$1"-*/bin/pnpm; do
      [ -x "$p" ] && { dirname "$p"; return; }
    done
  done < <(tool_dirs)
  if [ -x "$BUILD/pnpm/node_modules/.bin/pnpm" ] && [ "$("$BUILD/pnpm/node_modules/.bin/pnpm" --version)" = "$1" ]; then
    echo "$BUILD/pnpm/node_modules/.bin"; return
  fi
  say "installing pnpm $1 for this build (into workbench/.build/pnpm)" >&2   # stdout is the answer
  npm install --silent --no-audit --no-fund --prefix "$BUILD/pnpm" "pnpm@$1" >/dev/null || return 1
  echo "$BUILD/pnpm/node_modules/.bin"
}

[ -n "$REF" ] || die "workbench/HERMES_REF is empty"
mkdir -p "$BUILD"

NODE_DIR="$(find_node)" || die "Node.js 26 or newer is required (https://nodejs.org)"
export PATH="$NODE_DIR:$PATH"

if [ ! -d "$SRC/.git" ]; then
  say "fetching the upstream desktop source at ${REF:0:10}"
  case "$UPSTREAM" in
    http*|git@*) git clone --quiet --filter=blob:none --no-checkout "$UPSTREAM" "$SRC" ;;
    *)           git clone --quiet --no-checkout "$UPSTREAM" "$SRC" ;;
  esac
  git -C "$SRC" sparse-checkout set --no-cone \
    /apps/desktop/ /apps/shared/ /scripts/build/ /pm/ \
    /package.json /pnpm-lock.yaml /pnpm-workspace.yaml /.npmrc
fi
git -C "$SRC" cat-file -e "$REF^{commit}" 2>/dev/null || git -C "$SRC" fetch --quiet origin "$REF"
say "resetting the source to ${REF:0:10}"
git -C "$SRC" checkout --quiet --force --detach "$REF"
git -C "$SRC" clean -fdq -e node_modules -e .build -e dist-webapp

say "laying the product shell over apps/desktop"
cp -R "$HERE/src/." "$SRC/apps/desktop/src/"
for p in "$HERE"/patches/*.patch; do
  git -C "$SRC" apply --whitespace=nowarn "$p" || die "patch did not apply: $p"
done

PNPM_VERSION="$(node -e 'console.log(require(process.argv[1]).packages.pnpm.version)' "$SRC/pm/lock.json")"
PNPM_DIR="$(find_pnpm "$PNPM_VERSION")" || die "pnpm $PNPM_VERSION is required"
export PATH="$PNPM_DIR:$PATH"

say "building the web bundle (node $(node -v), pnpm $(pnpm --version))"
(cd "$SRC/apps/desktop" && node scripts/build-webapp.mjs)

rm -rf "$OUT"
cp -R "$SRC/apps/desktop/dist-webapp" "$OUT"
say "done: $OUT ($(du -sh "$OUT" | awk '{print $1}'))"

if [ "$TEST" = 1 ]; then
  # The web build installed every dependency of apps/desktop, dev ones included, in its own
  # workspace, a mirror of the source above.
  APP="$SRC/.build/webapp-workspace/apps/desktop"
  [ -x "$APP/node_modules/.bin/vitest" ] || die "no test dependencies in $APP"
  # Our tests: every test file in workbench/src.
  OURS=()
  while IFS= read -r f; do OURS+=("$f"); done < <(cd "$HERE" && find src -name '*.test.ts' -o -name '*.test.tsx' | sort)
  # The whole app is type-checked, our tests included; upstream's own tests are left out, as some
  # read fixtures from outside the part of the upstream repository this build checks out.
  {
    printf '{\n  "extends": "./tsconfig.json",\n  "include": ["src", "../shared/src"],\n'
    printf '  "exclude": ["e2e", "electron", "playwright.config.ts", "src/**/*.test.ts", "src/**/*.test.tsx"],\n'
    printf '  "files": [%s]\n}\n' "$(printf '"%s",' "${OURS[@]}" | sed 's/,$//')"
  } > "$APP/tsconfig.dealora-check.json"
  say "type check"
  (cd "$APP" && node_modules/.bin/tsc -p tsconfig.dealora-check.json --noEmit)
  say "product shell tests (${#OURS[@]} files)"
  (cd "$APP" && node_modules/.bin/vitest run --project ui "${OURS[@]}")
fi
