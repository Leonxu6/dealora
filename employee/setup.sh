#!/usr/bin/env bash
# Make a Hermes profile into a sales employee for your company. Safe to re-run.
#
#   employee/setup.sh                        # first time: the wizard (employee/wizard.py) asks
#                                            # your language, her model, your mailbox, your company
#   employee/setup.sh --again                # go through every question again
#   employee/setup.sh --preset dealora       # Dora as Dealora's own sales employee
#   employee/setup.sh --yes --set company.name=Acme --set company.region=Singapore ...
#                                            # no questions (scripts and CI)
#
# Options: --preset NAME | --answers FILE | --set KEY=VALUE | --yes (no questions) | --again   (the
# company profile, see employee/onboard.py), --force (replace employee files you edited), --no-model (choose her
# model later, with dealora model; --no-key is the same), --no-mail (bind the mailbox later, with
# dealora mail), --no-phone (connect Telegram or WhatsApp later, with dealora telegram or dealora whatsapp).
#
# Environment: PROFILE (default dora), HERMES_HOME (the Hermes installation, default ~/.hermes),
# WEBAPP_PORT (the workbench; default: the one already set up, else 9120), WEBAPP_HOST and
# WEBAPP_PUBLIC_URL (containers). Her model without questions, while she has none that works:
# DEALORA_MODEL_PROVIDER, DEALORA_MODEL and DEALORA_MODEL_BASE_URL with that provider's key
# variable (see .env.example; DEEPSEEK_API_KEY alone means DeepSeek). The key is stored in the
# profile's .env and nowhere else.
#
# An employee set up by a release before 0.2 worked a practice market of simulated buyers. Her
# records from it are moved to <profile>/archive/ and she starts afresh with real mail.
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
WIZARD_ARGS=()
RENDER_ARGS=()
NEED_MODEL=1
ASK=1          # 0 with --yes: no questions, even on a terminal
while [ $# -gt 0 ]; do
  case "$1" in
    --preset|--answers|--set)
      [ $# -ge 2 ] || { echo "$1 needs a value" >&2; exit 2; }
      ASK_ARGS+=("$1" "$2")
      case "$1:$2" in --set:boss_language=*) export DEALORA_LANGUAGE="${2#*=}" ;; esac
      shift ;;
    --preset=*|--answers=*|--set=*|--again)
      ASK_ARGS+=("$1")
      case "$1" in --set=boss_language=*) export DEALORA_LANGUAGE="${1#--set=boss_language=}" ;; esac ;;
    --yes) ASK_ARGS+=("$1"); ASK=0 ;;
    --no-mail) WIZARD_ARGS+=(--no-mail) ;;
    --no-phone) WIZARD_ARGS+=(--no-phone) ;;
    --force) RENDER_ARGS+=(--force) ;;
    --no-model|--no-key) NEED_MODEL=0; WIZARD_ARGS+=(--no-model) ;;
    -h|--help) awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "$0"; exit 0 ;;   # the header
    *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
  shift
done

# How it looks on a terminal (colours only there): employee/brand.sh.
# shellcheck source=brand.sh
. "$REPO/employee/brand.sh"
dl_init
say() { printf '%s→%s %s\n' "$DL_ACCENT" "$DL_R" "$*"; }
ok() { dl_ok "$@"; }
warn() { dl_warn "$@"; }
SETUP_LOG="$ROOT/logs/dealora-setup.log"          # what the runtime prints while she is set up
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
cfg_or_unset() { if [ -n "$2" ]; then cfg "$1" "$2"; else uncfg "$1"; fi; }
host_cfg() { run_hermes config set "$1" "$2" >/dev/null; }
host_get() { run_hermes config get "$1" 2>/dev/null; }
# The id of this profile's scheduled job with exactly this name, if there is one.
job_id() {
  { run_hermes -p "$PROFILE" cron list 2>/dev/null || true; } | awk -v want="$1" '
    /^  [0-9a-f]+( |$)/ { id = $1 }
    /^    Name:/ { name = $0; sub(/^    Name: +/, "", name); if (name == want) print id }'
}

# Python 3.9+ for the onboarding script: the one Hermes brought along, else the system's.
# The runtime's own Python first (its launcher prints the command it runs): its prompt_toolkit and
# rich give the setup wizard arrow keys and colour. Any Python 3.9 or newer does the rest.
runtime_python() {
  [ -n "${HERMES:-}" ] || return 1
  (cd /tmp && "$HERMES" --print-runtime-command 2>/dev/null) | sed -n 's/^\["\([^"]*\)".*/\1/p'
}
find_python() {
  local py
  for py in ${DEALORA_PYTHON:-} "$ROOT"/tools/python-*/bin/python3 runtime python3; do
    if [ "$py" = runtime ]; then py="$(runtime_python || true)"; [ -n "$py" ] || continue; fi
    if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import sys, zoneinfo; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
      command -v "$py"; return
    fi
  done
  return 1
}
PY="$(find_python)" || { echo "Python 3.9 or newer is needed" >&2; exit 1; }
onboard() { "$PY" "$REPO/employee/onboard.py" "$@"; }
# A line in the boss's language (employee/lines.py; before she has chosen one, the terminal's):
# tell say|echo KEY [NAME=VALUE...], or the line alone: told KEY [NAME=VALUE...].
told() {
  local text
  text="$("$PY" "$REPO/employee/lines.py" "$HOME_DIR" "$@" 2>/dev/null)" || text=""
  printf '%s\n' "${text:-$1}"
}
tell() {
  local how="$1"; shift
  "$how" "$(told "$@")"
}
answer() { onboard get "$HOME_DIR" "$1"; }

# Her model: chosen on the terminal (employee/modelbind.py, as dealora model does), or without
# questions from the environment. A script that gives neither stops here, before changing anything.
modelbind() { HERMES="$HERMES" "$PY" "$REPO/employee/modelbind.py" "$HOME_DIR" --profile "$PROFILE" "$@"; }
model_ready() { modelbind --check --offline >/dev/null 2>&1; }
MODEL_PROVIDER="${DEALORA_MODEL_PROVIDER:-}"
if [ -z "$MODEL_PROVIDER" ] && [ -n "${DEEPSEEK_API_KEY:-}" ]; then MODEL_PROVIDER=deepseek; fi
if [ "$NEED_MODEL" = 1 ] && [ -z "$MODEL_PROVIDER" ] && { [ "$ASK" = 0 ] || [ ! -t 0 ]; } && ! model_ready; then
  echo "she needs a model: set DEALORA_MODEL_PROVIDER and that provider's key (see .env.example)," >&2
  echo "or pass --no-model and choose it later with dealora model" >&2
  exit 1
fi

# The first setup of this profile, until her files are rendered once (a wizard stopped half way
# leaves a company profile, but no render).
FIRST=0
[ -f "$HOME_DIR/employee/rendered.json" ] || FIRST=1

# A new profile holds the runtime's own starter SOUL.md, nobody's work, so her first job
# description replaces it without a backup. Its fingerprint is noted when the profile is made: a
# first setup that stopped half way still knows it the next time.
STARTER="$HOME_DIR/employee/starter-soul"
soul_print() { cksum < "$HOME_DIR/SOUL.md" 2>/dev/null || true; }
if [ ! -d "$HOME_DIR" ]; then
  dl_spin "$(told creating profile="$PROFILE")" "" "$SETUP_LOG"
  run_hermes profile create "$PROFILE" --description "AI sales employee: finds customers, researches them, writes to them and follows up, around the clock" >/dev/null
  mkdir -p "$HOME_DIR/employee" && soul_print > "$STARTER"
  dl_done 0
fi

# Her model from the environment, while she has none that works (scripts, Docker).
if [ -n "$MODEL_PROVIDER" ] && ! model_ready; then
  say "her model"
  modelbind --lang "$("$PY" "$REPO/employee/lines.py" "$HOME_DIR" language 2>/dev/null || echo en)" --provider "$MODEL_PROVIDER" \
    ${DEALORA_MODEL:+--model "$DEALORA_MODEL"} || {
    echo "her model is not set up: fix DEALORA_MODEL_PROVIDER or its key and run setup again, or run dealora model" >&2
    exit 1
  }
fi

# On a terminal the wizard asks everything (language, model, mailbox, company, you, price, limits,
# starting by herself); otherwise the answers given are taken as they are.
if [ "$ASK" = 1 ] && [ -t 0 ]; then
  HERMES="$HERMES" "$PY" "$REPO/employee/wizard.py" "$HOME_DIR" --profile "$PROFILE" \
    ${ASK_ARGS[@]+"${ASK_ARGS[@]}"} ${WIZARD_ARGS[@]+"${WIZARD_ARGS[@]}"}
else
  tell say company_profile
  onboard ask "$HOME_DIR" ${ASK_ARGS[@]+"${ASK_ARGS[@]}"}
fi

if [ "$FIRST" = 1 ] && [ -s "$STARTER" ] && [ "$(soul_print)" = "$(cat "$STARTER")" ]; then
  rm -f -- "$HOME_DIR/SOUL.md"
fi
onboard render "$HOME_DIR" ${RENDER_ARGS[@]+"${RENDER_ARGS[@]}"}
rm -f -- "$STARTER"

# From the practice market (releases before 0.2) to real mail. Her records were made with simulated
# buyers: they move to the archive, and her conversation with them is archived too, so she starts
# afresh. The gateway must not have her database open while it moves.
DATA_DIR="$HOME_DIR/plugin-data/dealora"
gateway_serves_her() {
  local pid
  [ ! -e "$HOME_DIR/gateway.parked" ] || return 1
  pid="$(sed -n 's/.*"pid": *\([0-9][0-9]*\).*/\1/p' "$ROOT/gateway.pid" 2>/dev/null | head -n 1)"
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}
if [ -e "$DATA_DIR/webhook.json" ] || [ -n "$(job_id "dealora-simulator (test)")" ]; then
  if gateway_serves_her; then
    tell echo upgrade_running >&2
    exit 1
  fi
  ARCHIVE="$HOME_DIR/archive/practice-market-$(date +%Y%m%d-%H%M%S)"
  tell say upgrade_moving archive="$ARCHIVE"
  mkdir -p "$ARCHIVE/desk"
  if [ -d "$DATA_DIR" ]; then mv "$DATA_DIR" "$ARCHIVE/plugin-data"; fi
  for folder in companies market reviews worklog; do
    if [ -d "$HOME_DIR/desk/$folder" ]; then mv "$HOME_DIR/desk/$folder" "$ARCHIVE/desk/$folder"; fi
  done
  for id in $(job_id "dealora-simulator (test)"); do
    run_hermes -p "$PROFILE" cron remove "$id" >/dev/null
  done
  rm -f "$HOME_DIR/scripts/dealora_simulator_tick.py"
  run_hermes -p "$PROFILE" sessions archive --title "Bot Chat" --include-open --yes >/dev/null 2>&1 \
    || tell say upgrade_conversation
  # The reply webhook the simulated buyers posted to; the host's webhook listener goes too when
  # nothing else uses it.
  run_hermes config unset "platforms.webhook.extra.routes.$PROFILE-email-reply" >/dev/null 2>&1 || true
  if ! host_get platforms.webhook.extra.routes 2>/dev/null | grep -q '^[A-Za-z0-9_-]*:'; then
    host_cfg platforms.webhook.enabled false
  fi
  # v0.1 sent at any hour ("always") to simulated buyers who answered within minutes. Real mail
  # waits for working hours: set here, because `tune` below keeps a value already there.
  cfg plugins.entries.dealora.settings.send_window business_hours
fi
mkdir -p "$HOME_DIR/desk/companies" "$HOME_DIR/desk/market" "$HOME_DIR/desk/reviews" "$HOME_DIR/desk/worklog"

# Everything from here to her prompts' refresh is quiet: one line that turns while it runs (it stops
# with the script at a failure, as set -e has it).
dl_spin "$(told setting_up)" "" "$SETUP_LOG"

# The dealora plugin, linked from this repo.
mkdir -p "$HOME_DIR/plugins"
ln -sfn "$REPO/plugin/dealora" "$HOME_DIR/plugins/dealora"
run_hermes -p "$PROFILE" plugins enable dealora >/dev/null

# From the company profile.
cfg timezone "$(answer tz.name)"
cfg plugins.entries.dealora.settings.language "$(answer boss_language)"
# Her emails go out in the owner's name, with their signature (dealora mail binds the mailbox).
cfg_or_unset plugins.entries.dealora.settings.owner_name "$(answer owner.name)"
cfg_or_unset plugins.entries.dealora.settings.owner_title "$(answer owner.title)"
cfg plugins.entries.dealora.settings.signature "$(onboard get "$HOME_DIR" signature)"
uncfg plugins.entries.dealora.settings.sender
# The skills setup rendered; skills the employee writes herself go to the profile's own skills folder.
cfg skills.external_dirs "[\"$HOME_DIR/employee/skills\"]"
uncfg plugins.entries.dealora.settings.skills_dir

# Her thinking is shown in the workbench. (Her model is chosen at the end.)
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
# Mail: sent on working days 9:00-18:00 her time, at most 30 first emails a day (follow-ups and
# replies are not counted), an unanswered email chased after 3 working days.
tune plugins.entries.dealora.settings.send_window business_hours
cfg_default plugins.entries.dealora.settings.daily_first_emails 30
tune plugins.entries.dealora.settings.follow_up_workdays 3
uncfg plugins.entries.dealora.settings.follow_up_hours
# The runtime's own email channel would read the owner's mailbox too, mark their mail read and answer
# it itself. She reads it through the plugin instead.
cfg platforms.email.enabled false
tune plugins.entries.dealora.settings.idle_minutes 60      # "idle" event after an hour with nothing to do
# The daily cap on spending is in the boss's currency (10 yuan or HK dollars, or 1.5 US dollars,
# unless set). Before 0.2 it was in yuan: a cap set then stays, in yuan.
OLD_CAP="$(run_hermes -p "$PROFILE" config get plugins.entries.dealora.settings.daily_cap_cny 2>/dev/null || true)"
if [ -n "$OLD_CAP" ]; then
  cfg_default plugins.entries.dealora.settings.daily_cap "$OLD_CAP"
  cfg_default plugins.entries.dealora.settings.currency CNY
fi
uncfg plugins.entries.dealora.settings.daily_cap_cny
uncfg plugins.entries.dealora.settings.usd_cny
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

# Earlier releases ran her heartbeat and daily review as cron jobs; the plugin's scheduler does both now.
for name in "[bot:$PROFILE] 心跳" "[bot:$PROFILE] 每日复盘"; do
  for id in $(job_id "$name"); do
    run_hermes -p "$PROFILE" cron remove "$id" >/dev/null
  done
done
rm -f "$HOME_DIR/scripts/dealora_heartbeat.py"

# kanban.dispatch_profiles is an allow-list; with only the host on it, the shared dispatcher
# never spawns a worker for an employee. Left alone when it is already set.
if ! host_get kanban.dispatch_profiles >/dev/null; then
  host_cfg kanban.dispatch_profiles '["default"]'
fi
# The plugin used to run on the host too, only to release employees' due cards.
if [ "$(readlink "$ROOT/plugins/dealora" 2>/dev/null || true)" = "$REPO/plugin/dealora" ]; then
  run_hermes plugins disable dealora >/dev/null 2>&1 || true
  rm -f "$ROOT/plugins/dealora"
  run_hermes config unset plugins.entries.dealora >/dev/null 2>&1 || true
fi

# Her workbench.
host_cfg webapp.enabled true
if [ -n "${WEBAPP_PORT:-}" ]; then host_cfg webapp.port "$WEBAPP_PORT"; fi
# In a container the workbench listens on every interface, behind a password (see docker-compose.yml).
if [ -n "${WEBAPP_HOST:-}" ]; then host_cfg webapp.host "$WEBAPP_HOST"; fi
if [ -n "${WEBAPP_PUBLIC_URL:-}" ]; then host_cfg webapp.public_url "$WEBAPP_PUBLIC_URL"; fi

# A conversation keeps the instructions it was created with. This asks every continuing one
# (the main session above all) to rebuild them from the current SOUL.md and skills on its next turn.
run_hermes -p "$PROFILE" sessions refresh-prompts >/dev/null 2>&1 || true
dl_done 0

# What she still lacks (the wizard offered both).
# From the installer, its own last word says what to run first.
[ -n "${DEALORA_FROM_INSTALL:-}" ] || model_ready || tell warn no_model
mail_bound() {
  grep -q '^EMAIL_PASSWORD=.\+' "$HOME_DIR/.env" 2>/dev/null \
    && run_hermes -p "$PROFILE" config get plugins.entries.dealora.settings.mail_address 2>/dev/null | grep -q '@'
}
mail_bound || tell warn no_mail

tell ok ready company="$(answer company.name)"
if [ -e "$HOME_DIR/gateway.parked" ]; then
  say "the profile is parked: remove $HOME_DIR/gateway.parked before the gateway should serve it"
fi
