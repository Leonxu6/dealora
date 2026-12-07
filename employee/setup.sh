#!/usr/bin/env bash
# Make a Hermes profile into a sales employee for your company. Safe to re-run.
#
#   employee/setup.sh                        # first time: asks about your company
#   employee/setup.sh --again                # go through the company questions again
#   employee/setup.sh --preset dealora       # Dora as Dealora's own sales employee
#   employee/setup.sh --yes --set company.name=Acme --set company.region=Singapore ...
#                                            # no questions (scripts and CI)
#
# Options: --preset NAME | --answers FILE | --set KEY=VALUE | --yes | --again   (the company profile,
# see employee/onboard.py), --force (replace employee files you edited), --no-key (configure
# without a DeepSeek key for now).
#
# Environment: PROFILE (default dora), HERMES_HOME (the Hermes installation, default ~/.hermes),
# WEBHOOK_PORT (default: the one already set up, else 8644), WEBAPP_PORT (the workbench; default:
# the one already set up, else 9120), WEBAPP_HOST and WEBAPP_PUBLIC_URL (containers),
# DEEPSEEK_API_KEY (first run only; it is stored in the profile's .env and nowhere else).
#
# The company profile and the files made from it (SOUL.md, employee/skills, desk/knowledge) live
# in the profile; the dealora plugin is linked from this repo. Settings you tuned are kept: after
# the profile's first setup, only a setting that is not set yet gets its default.
#
# This only configures. It does not start the gateway, and it leaves a parked profile
# (a gateway.parked file in the profile home) parked.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
PROFILE="${PROFILE:-dora}"
ROOT="${HERMES_HOME:-$HOME/.hermes}"
export PATH="$HOME/.local/bin:$PATH"
HERMES="${HERMES:-$(command -v hermes || true)}"
[ -n "$HERMES" ] || { echo "hermes not found; install Hermes first (see the README)" >&2; exit 1; }
HOME_DIR="$ROOT/profiles/$PROFILE"

ASK_ARGS=()
RENDER_ARGS=()
NEED_KEY=1
while [ $# -gt 0 ]; do
  case "$1" in
    --preset|--answers|--set)
      [ $# -ge 2 ] || { echo "$1 needs a value" >&2; exit 2; }
      ASK_ARGS+=("$1" "$2"); shift ;;
    --preset=*|--answers=*|--set=*|--yes|--again) ASK_ARGS+=("$1") ;;
    --force) RENDER_ARGS+=(--force) ;;
    --no-key) NEED_KEY=0 ;;
    -h|--help) sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
  shift
done

say() { printf '\033[36m→\033[0m %s\n' "$*"; }
# The runtime, run from /tmp. Its Docker image ships without pnpm, which nothing in that image runs
# (the image's own Dockerfile says so), and the runtime's install check reports it on every command.
# That one line is dropped, so a setup in Docker does not print it forty times; everything else comes
# through, and so does the runtime's exit status.
IMAGE_NOTICE="install out of sync (pnpm: not installed or outdated) — this docker-managed install"
run_hermes() {
  (cd /tmp && { "$HERMES" "$@" 2>&1 1>&3 3>&- | { grep -vF "$IMAGE_NOTICE" || true; } >&2; exit "${PIPESTATUS[0]}"; } 3>&1)
}
cfg() { run_hermes -p "$PROFILE" config set "$1" "$2" >/dev/null; }
# A default: written only when the profile has no value yet, so whatever was tuned stays.
cfg_default() { run_hermes -p "$PROFILE" config get "$1" >/dev/null 2>&1 || cfg "$1" "$2"; }
# A tunable setting: written on the profile's first setup, afterwards only when it has no value.
# (A new profile already holds the runtime's own defaults, such as its default model, which
# "only when unset" alone would keep.)
tune() { if [ "$FIRST" = 1 ]; then cfg "$1" "$2"; else cfg_default "$1" "$2"; fi; }
uncfg() { run_hermes -p "$PROFILE" config unset "$1" >/dev/null 2>&1 || true; }
host_cfg() { run_hermes config set "$1" "$2" >/dev/null; }
host_get() { run_hermes config get "$1" 2>/dev/null; }
# The id of this profile's scheduled job with exactly this name, if there is one.
job_id() {
  { run_hermes -p "$PROFILE" cron list 2>/dev/null || true; } | awk -v want="$1" '
    /^  [0-9a-f]+( |$)/ { id = $1 }
    /^    Name:/ { name = $0; sub(/^    Name: +/, "", name); if (name == want) print id }'
}

# Python 3.9+ for the onboarding script: the one Hermes brought along, else the system's.
find_python() {
  local py
  for py in ${DEALORA_PYTHON:-} "$ROOT"/tools/python-*/bin/python3 python3; do
    if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import sys, zoneinfo; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
      command -v "$py"; return
    fi
  done
  return 1
}
PY="$(find_python)" || { echo "Python 3.9 or newer is needed" >&2; exit 1; }
onboard() { "$PY" "$REPO/employee/onboard.py" "$@"; }
answer() { onboard get "$HOME_DIR" "$1"; }

# The first setup of this profile, until it has a company profile.
FIRST=0
[ -f "$HOME_DIR/employee/company.json" ] || FIRST=1

if [ ! -d "$HOME_DIR" ]; then
  say "creating profile $PROFILE"
  run_hermes profile create "$PROFILE" --description "AI sales employee: finds customers, researches them, writes to them and follows up, around the clock" >/dev/null
fi

say "company profile"
onboard ask "$HOME_DIR" ${ASK_ARGS[@]+"${ASK_ARGS[@]}"}

say "job description, skills and company notes for $(answer company.name)"
onboard render "$HOME_DIR" ${RENDER_ARGS[@]+"${RENDER_ARGS[@]}"}
mkdir -p "$HOME_DIR/desk/companies" "$HOME_DIR/desk/market" "$HOME_DIR/desk/reviews" "$HOME_DIR/desk/worklog"

say "dealora plugin"
mkdir -p "$HOME_DIR/plugins"
ln -sfn "$REPO/plugin/dealora" "$HOME_DIR/plugins/dealora"
run_hermes -p "$PROFILE" plugins enable dealora >/dev/null

say "settings"
# From the company profile.
cfg timezone "$(answer tz.name)"
cfg plugins.entries.dealora.settings.sender "$(answer sender)"
cfg plugins.entries.dealora.settings.language "$(answer boss_language)"
# The skills setup rendered; skills the employee writes herself go to the profile's own skills folder.
cfg skills.external_dirs "[\"$HOME_DIR/employee/skills\"]"
uncfg plugins.entries.dealora.settings.skills_dir

# Model: DeepSeek, the one this release is tested with; thinking visible.
tune model.provider deepseek
tune model.default deepseek-flash
# A new profile points model.base_url at another provider's endpoint; DeepSeek's own is the default.
if [ "$FIRST" = 1 ]; then uncfg model.base_url; fi
tune display.show_reasoning true

# One lifelong main session (the Bot Chat). It stays in memory with nobody watching,
# compacts in place at 120K tokens, and sees all of our tools without searching for them.
cfg sessions.orphan_end_grace_s 0
tune compression.threshold_tokens 120000
cfg tools.tool_search.enabled off
# What the boss types while she is busy lands after her current tool call, without stopping the turn.
cfg display.busy_input_mode steer

# Sub-agents: at most 3 at once (the plugin refuses the 4th before Hermes would run it
# inline), 80 steps each, ended after 15 minutes without activity.
cfg delegation.max_concurrent_children 3
tune delegation.max_iterations 80
tune delegation.child_timeout_seconds 900
# The task board and scheduled jobs are replaced by the plugin's agenda and inbox;
# "clarify" would stop and wait for the boss, decision_ask does not.
cfg agent.disabled_toolsets '["kanban", "cronjob", "clarify"]'

# Dangerous commands wait for a person and are refused after 30 seconds. The default
# ("smart") lets another model approve them, and it approved `rm -rf` in under a second.
cfg approvals.mode manual
cfg approvals.timeout 30

# Hermes does not rewrite her skills or memory behind her back (phase 1).
cfg auxiliary.background_review.enabled false
cfg memory.nudge_interval 0
cfg skills.creation_nudge_interval 0
cfg curator.enabled false

# The plugin feeds events into the main session.
cfg plugins.entries.dealora.allow_gateway_injection true
# Simulated market: chase an unanswered email after 3 hours instead of 3 days.
tune plugins.entries.dealora.settings.follow_up_hours 3
tune plugins.entries.dealora.settings.send_window always
tune plugins.entries.dealora.settings.idle_minutes 60      # "idle" event after an hour with nothing to do
tune plugins.entries.dealora.settings.daily_cap_cny 10     # at the cap only replies, the boss and the daily review get through
tune plugins.entries.dealora.settings.usd_cny 7.2
tune plugins.entries.dealora.settings.low_water 5          # fewer ready-to-email companies than this: go find more
tune plugins.entries.dealora.settings.max_workers 3

# Settings of the task-card architecture this replaced.
uncfg kanban.auto_decompose
uncfg kanban.auto_subscribe_on_create
uncfg kanban.max_in_progress
uncfg plugins.stream_reasoning_deltas
uncfg loops.max_ticks

# A local proxy in fake-IP mode (Clash) answers DNS with 198.18.0.0/15, which Hermes's
# URL safety check reads as an internal network. Declare the range only where DNS does that.
if "$PY" -c "import socket,ipaddress,sys; sys.exit(0 if ipaddress.ip_address(socket.gethostbyname('example.com')) in ipaddress.ip_network('198.18.0.0/15') else 1)" 2>/dev/null; then
  cfg security.fake_ip_ranges '["198.18.0.0/15"]'
fi

ENV_FILE="$HOME_DIR/.env"
touch "$ENV_FILE" && chmod 600 "$ENV_FILE"
if ! grep -q '^DEEPSEEK_API_KEY=.\+' "$ENV_FILE"; then
  if [ -z "${DEEPSEEK_API_KEY:-}" ] && [ "$NEED_KEY" = 1 ] && [ -t 0 ]; then
    printf '  DeepSeek API key (platform.deepseek.com; input hidden): '
    read -rs DEEPSEEK_API_KEY && echo
  fi
  if [ -n "${DEEPSEEK_API_KEY:-}" ]; then
    grep -v '^DEEPSEEK_API_KEY=' "$ENV_FILE" > "$ENV_FILE.tmp" || true
    printf 'DEEPSEEK_API_KEY=%s\n' "$DEEPSEEK_API_KEY" >> "$ENV_FILE.tmp"
    mv "$ENV_FILE.tmp" "$ENV_FILE" && chmod 600 "$ENV_FILE"
    say "DeepSeek key stored in $ENV_FILE"
  elif [ "$NEED_KEY" = 1 ]; then
    echo "a DeepSeek API key is needed: set DEEPSEEK_API_KEY, or pass --no-key to add it later" >&2
    exit 1
  else
    say "no DeepSeek key yet: add DEEPSEEK_API_KEY=... to $ENV_FILE before starting her"
  fi
fi

say "retiring the old heartbeat and daily-review jobs (the plugin's scheduler does both)"
for name in "[bot:$PROFILE] 心跳" "[bot:$PROFILE] 每日复盘"; do
  for id in $(job_id "$name"); do
    run_hermes -p "$PROFILE" cron remove "$id" >/dev/null
  done
done
rm -f "$HOME_DIR/scripts/dealora_heartbeat.py"

say "simulated buyers (a script job inside the gateway, every minute)"
mkdir -p "$HOME_DIR/scripts"   # cron scripts must live inside the profile
sed -e "s#@REPO@#$REPO#" -e "s#@HOME@#$HOME_DIR#" "$REPO/employee/scripts/dealora_simulator_tick.py" \
  > "$HOME_DIR/scripts/dealora_simulator_tick.py"
if [ -z "$(job_id "dealora-simulator (test)")" ]; then
  run_hermes -p "$PROFILE" cron create "every 1m" --no-agent --script dealora_simulator_tick.py \
    --deliver local --name "dealora-simulator (test)" >/dev/null
fi

# kanban.dispatch_profiles is an allow-list; with only the host on it, the shared dispatcher
# never spawns a worker for an employee. Left alone when it is already set.
if ! host_get kanban.dispatch_profiles >/dev/null; then
  say "host profile: the task board does not start workers for employees"
  host_cfg kanban.dispatch_profiles '["default"]'
fi
# The plugin used to run on the host too, only to release employees' due cards.
if [ "$(readlink "$ROOT/plugins/dealora" 2>/dev/null || true)" = "$REPO/plugin/dealora" ]; then
  run_hermes plugins disable dealora >/dev/null 2>&1 || true
  rm -f "$ROOT/plugins/dealora"
  run_hermes config unset plugins.entries.dealora >/dev/null 2>&1 || true
fi

say "reply webhook and workbench on the host gateway"
WEBHOOK_PORT="${WEBHOOK_PORT:-$(host_get platforms.webhook.extra.port || echo 8644)}"
DATA_DIR="$HOME_DIR/plugin-data/dealora"
SECRET_FILE="$DATA_DIR/webhook-secret"
mkdir -p "$DATA_DIR"
if [ ! -s "$SECRET_FILE" ]; then
  (umask 077 && openssl rand -hex 24 > "$SECRET_FILE")
fi
host_cfg platforms.webhook.enabled true
host_cfg platforms.webhook.extra.port "$WEBHOOK_PORT"
host_cfg platforms.webhook.extra.host 127.0.0.1
host_cfg "platforms.webhook.extra.routes.$PROFILE-email-reply" \
  "{\"secret\": \"$(cat "$SECRET_FILE")\", \"signature\": \"generic\", \"profile\": \"$PROFILE\", \"prompt\": \"DEALORA_EMAIL_REPLY email_id={email_id} company_id={company_id}\"}"
# Where the simulated buyers post their replies.
printf '{"url": "http://127.0.0.1:%s/p/%s/webhooks/%s-email-reply"}\n' "$WEBHOOK_PORT" "$PROFILE" "$PROFILE" \
  > "$DATA_DIR/webhook.json"
host_cfg webapp.enabled true
if [ -n "${WEBAPP_PORT:-}" ]; then host_cfg webapp.port "$WEBAPP_PORT"; fi
# In a container the workbench listens on every interface, behind a password (see docker-compose.yml).
if [ -n "${WEBAPP_HOST:-}" ]; then host_cfg webapp.host "$WEBAPP_HOST"; fi
if [ -n "${WEBAPP_PUBLIC_URL:-}" ]; then host_cfg webapp.public_url "$WEBAPP_PUBLIC_URL"; fi

# A conversation keeps the instructions it was created with. This asks every continuing one
# (the main session above all) to rebuild them from the current SOUL.md and skills on its next turn.
run_hermes -p "$PROFILE" sessions refresh-prompts >/dev/null 2>&1 || true

say "done: she works for $(answer company.name); her profile is $PROFILE, at $HOME_DIR"
if [ -e "$HOME_DIR/gateway.parked" ]; then
  say "the profile is parked: remove $HOME_DIR/gateway.parked before the gateway should serve it"
fi
