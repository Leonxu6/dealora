#!/usr/bin/env bash
# Install Dealora: an AI sales employee who works around the clock.
#
#   curl -fsSL https://raw.githubusercontent.com/Leonxu6/dealora/main/install.sh | bash
#
# Everything goes under ~/.dealora: this repository, and the agent runtime it runs on (Hermes
# Agent, pinned to the version this release is tested with) with its own data folder. An
# existing Hermes installation and its `hermes` command are left alone. Then it asks about your
# company, starts the employee and opens her workbench.
#
# Options:
#   --version TAG        the Dealora release to install (default: the latest release)
#   --build-workbench    build the workbench from source instead of downloading it
#   --no-start           install and set up, but do not start her
#   --yes, --set KEY=VALUE, --answers FILE, --preset NAME, --no-key
#                        passed to `dealora setup` (--yes: no questions)
#
# Environment: DEALORA_HOME (default ~/.dealora), DEEPSEEK_API_KEY, WEBAPP_PORT, WEBHOOK_PORT,
# DEALORA_REPO_URL and HERMES_REPO_URL (another place to get the code from, such as a mirror),
# DEALORA_WORKBENCH_TARBALL (a workbench bundle to use, path or URL).
set -euo pipefail

DEALORA_HOME="${DEALORA_HOME:-$HOME/.dealora}"
DEALORA_REPO_URL="${DEALORA_REPO_URL:-https://github.com/Leonxu6/dealora.git}"
GITHUB_REPO="Leonxu6/dealora"
VERSION=""
BUILD_WORKBENCH=0
START=1
SETUP_ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --version) VERSION="$2"; shift ;;
    --version=*) VERSION="${1#*=}" ;;
    --build-workbench) BUILD_WORKBENCH=1 ;;
    --no-start) START=0 ;;
    --set|--answers|--preset) SETUP_ARGS+=("$1" "$2"); shift ;;
    --set=*|--answers=*|--preset=*|--yes|--no-key) SETUP_ARGS+=("$1") ;;
    -h|--help) sed -n '2,22p' "$0" 2>/dev/null | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

say() { printf '\033[36m→\033[0m %s\n' "$*"; }
die() { printf '\033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }
has() { command -v "$1" >/dev/null 2>&1; }

case "$(uname -s)" in
  Darwin|Linux) ;;
  *) die "Dealora installs on macOS and Linux; on Windows use WSL, or Docker (see docs/deployment.md)" ;;
esac
for tool in git curl tar openssl; do has "$tool" || die "$tool is needed"; done
mkdir -p "$DEALORA_HOME"

# ------------------------------------------------------------------------- Dealora itself
here="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
if [ -n "$here" ] && [ -f "$here/plugin/dealora/__init__.py" ] && [ -f "$here/bin/dealora" ]; then
  REPO="$here"                                    # run from a checkout: use it
  say "using this checkout: $REPO"
else
  REPO="$DEALORA_HOME/dealora"
  if [ -z "$VERSION" ]; then
    VERSION="$(curl -fsSL --max-time 15 "https://api.github.com/repos/$GITHUB_REPO/releases/latest" 2>/dev/null \
      | sed -n 's/.*"tag_name": *"\([^"]*\)".*/\1/p' | head -n 1 || true)"
    VERSION="${VERSION:-main}"
  fi
  if [ -d "$REPO/.git" ]; then
    say "updating Dealora to $VERSION"
    git -C "$REPO" fetch -q --depth 1 origin "$VERSION" && git -C "$REPO" checkout -q --detach FETCH_HEAD
  else
    say "downloading Dealora $VERSION"
    git clone -q --depth 1 --branch "$VERSION" "$DEALORA_REPO_URL" "$REPO"
  fi
fi

# ------------------------------------------------------------------------- the agent runtime
ROOT="$DEALORA_HOME/hermes"
HERMES_SHA="$(awk 'NF { print $1; exit }' "$REPO/workbench/HERMES_REF")"
HERMES_VERSION="$(awk 'NF { print $NF; exit }' "$REPO/workbench/HERMES_REF")"
HERMES="$ROOT/hermes-agent/.hermes/bin/hermes"
installed="$([ -x "$HERMES" ] && (cd /tmp && HERMES_HOME="$ROOT" "$HERMES" --version 2>/dev/null) | grep -Eo 'v[0-9]+\.[0-9]+\.[0-9]+' | head -n 1 || true)"
if [ "$installed" = "$HERMES_VERSION" ]; then
  say "agent runtime: Hermes Agent $installed (already installed)"
else
  say "installing the agent runtime: Hermes Agent $HERMES_VERSION into $ROOT (a few minutes)"
  installer="$(mktemp "${TMPDIR:-/tmp}/hermes-install.XXXXXX")"
  if [ -d "${HERMES_REPO_URL:-}" ]; then
    git -C "$HERMES_REPO_URL" show "$HERMES_SHA:scripts/install.sh" > "$installer"
  else
    curl -fsSL "https://raw.githubusercontent.com/NousResearch/hermes-agent/$HERMES_SHA/scripts/install.sh" -o "$installer"
  fi
  HERMES_HOME="$ROOT" bash "$installer" --hermes-home "$ROOT" --commit "$HERMES_SHA" \
    --non-interactive --skip-browser --skip-computer-use
  rm -f "$installer"
  [ -x "$HERMES" ] || die "the agent runtime did not install (see $ROOT/logs/install.log)"
fi

# ------------------------------------------------------------------------- the workbench
if [ ! -f "$REPO/workbench/dist/index.html" ]; then
  tarball="${DEALORA_WORKBENCH_TARBALL:-}"
  if [ -z "$tarball" ] && [ "$BUILD_WORKBENCH" = 0 ] && [ -n "$VERSION" ] && [ "$VERSION" != main ]; then
    tarball="https://github.com/$GITHUB_REPO/releases/download/$VERSION/dealora-workbench-$VERSION.tar.gz"
  fi
  got=0
  if [ -n "$tarball" ]; then
    say "downloading the workbench"
    mkdir -p "$REPO/workbench/dist"
    if [ -f "$tarball" ]; then
      tar -xzf "$tarball" -C "$REPO/workbench/dist" && got=1
    elif curl -fsSL "$tarball" | tar -xz -C "$REPO/workbench/dist"; then
      got=1
    fi
    [ -f "$REPO/workbench/dist/index.html" ] || got=0
  fi
  if [ "$got" = 0 ]; then
    say "building the workbench from source (needs Node.js 26 and pnpm; a few minutes)"
    HERMES_HOME="$ROOT" bash "$REPO/workbench/scripts/build.sh" \
      || echo "  the workbench did not build: she still works; build it later with workbench/scripts/build.sh" >&2
  fi
fi

# ------------------------------------------------------------------------- the dealora command
mkdir -p "$HOME/.local/bin"
link="$HOME/.local/bin/dealora"
if [ ! -e "$link" ] || [ -L "$link" ]; then
  ln -sfn "$REPO/bin/dealora" "$link"
else
  echo "  $link exists and is not ours; use $REPO/bin/dealora" >&2
fi
printf 'HERMES_HOME=%s\nPROFILE=%s\n' "$ROOT" "dora" > "$DEALORA_HOME/dealora.env"
DEALORA="$REPO/bin/dealora"

# Ports, the first time: the defaults, unless another Hermes installation here uses them or they
# are taken. Later runs keep what setup recorded.
busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
free_port() { local p="$1"; while busy "$p"; do p=$((p + 1)); done; echo "$p"; }
if [ ! -d "$ROOT/profiles/dora" ]; then
  if [ -d "$HOME/.hermes" ]; then
    export WEBAPP_PORT="${WEBAPP_PORT:-$(free_port 9130)}" WEBHOOK_PORT="${WEBHOOK_PORT:-$(free_port 8654)}"
  else
    export WEBAPP_PORT="${WEBAPP_PORT:-$(free_port 9120)}" WEBHOOK_PORT="${WEBHOOK_PORT:-$(free_port 8644)}"
  fi
fi

# ------------------------------------------------------------------------- her company
say "setting her up"
if [ -t 0 ]; then
  "$DEALORA" setup ${SETUP_ARGS[@]+"${SETUP_ARGS[@]}"}
elif [ -r /dev/tty ] && { : < /dev/tty; } 2>/dev/null; then
  "$DEALORA" setup ${SETUP_ARGS[@]+"${SETUP_ARGS[@]}"} < /dev/tty   # piped from curl: ask on the terminal
else
  "$DEALORA" setup --yes ${SETUP_ARGS[@]+"${SETUP_ARGS[@]}"}
fi

if [ "$START" = 1 ] && grep -q '^DEEPSEEK_API_KEY=.\+' "$ROOT/profiles/dora/.env" 2>/dev/null; then
  "$DEALORA" start
else
  say "ready: add the DeepSeek key if you skipped it, then: dealora start"
fi

cat <<EOF

  Dealora is installed.
    dealora open      the workbench (a new sign-in link each time)
    dealora status    what she did today and what she spent
    dealora stop      stop her;  dealora start to start her again
    dealora doctor    check the installation
  If the dealora command is not found, open a new terminal or add ~/.local/bin to PATH.
EOF
