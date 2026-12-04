#!/usr/bin/env bash
# Turn a Hermes profile into Dora, Dealora's AI sales employee. Safe to re-run.
#
#   DEEPSEEK_API_KEY=sk-... employee/setup.sh     # first time (the key goes into the profile's .env only)
#   employee/setup.sh                              # later runs keep the existing key
#
# SOUL.md, the knowledge folder and the dealora plugin are symlinked from this repo,
# and skills are read from employee/skills (skills.external_dirs), so edits here take
# effect without copying.
#
# This only configures. It does not start the gateway, and it leaves a parked profile
# (a gateway.parked file in the profile home) parked.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
PROFILE="${PROFILE:-dora}"
export PATH="$HOME/.local/bin:$PATH"
HERMES="$(command -v hermes)" || { echo "hermes not found; install Hermes first" >&2; exit 1; }
HOME_DIR="$HOME/.hermes/profiles/$PROFILE"

say() { printf '\033[36m→\033[0m %s\n' "$*"; }
cfg() { (cd /tmp && "$HERMES" -p "$PROFILE" config set "$1" "$2" >/dev/null); }
uncfg() { (cd /tmp && "$HERMES" -p "$PROFILE" config unset "$1" >/dev/null 2>&1) || true; }
host_cfg() { (cd /tmp && "$HERMES" config set "$1" "$2" >/dev/null); }
# The id of this profile's scheduled job with exactly this name, if there is one.
job_id() {
  (cd /tmp && "$HERMES" -p "$PROFILE" cron list 2>/dev/null || true) | awk -v want="$1" '
    /^  [0-9a-f]+( |$)/ { id = $1 }
    /^    Name:/ { name = $0; sub(/^    Name: +/, "", name); if (name == want) print id }'
}

if [ ! -d "$HOME_DIR" ]; then
  say "creating profile $PROFILE"
  "$HERMES" profile create "$PROFILE" --description "Dealora 的 AI 销售员工：24 小时找客户、调研、写信、跟进"
fi

say "job description, knowledge and desk"
ln -sfn "$REPO/employee/SOUL.md" "$HOME_DIR/SOUL.md"
mkdir -p "$HOME_DIR/desk/companies" "$HOME_DIR/desk/market" "$HOME_DIR/desk/reviews" "$HOME_DIR/desk/worklog"
ln -sfn "$REPO/employee/knowledge" "$HOME_DIR/desk/knowledge"

say "dealora plugin"
mkdir -p "$HOME_DIR/plugins"
ln -sfn "$REPO/plugin/dealora" "$HOME_DIR/plugins/dealora"
(cd /tmp && "$HERMES" -p "$PROFILE" plugins enable dealora >/dev/null)

say "settings"
# Model: DeepSeek for the first wave (available in HK), thinking visible.
cfg model.provider deepseek
cfg model.default deepseek-flash
cfg display.show_reasoning true
cfg timezone Asia/Hong_Kong
# Skills come from the repo; skills the employee writes itself go to the profile.
cfg skills.external_dirs "[\"$REPO/employee/skills\"]"

# One lifelong main session (the Bot Chat). It stays in memory with nobody watching,
# compacts in place at 120K tokens, and sees all of our tools without searching for them.
cfg sessions.orphan_end_grace_s 0
cfg compression.threshold_tokens 120000
cfg tools.tool_search.enabled off
# What the boss types while she is busy lands after her current tool call, without stopping the turn.
cfg display.busy_input_mode steer

# Sub-agents: at most 3 at once (the plugin refuses the 4th before Hermes would run it
# inline), 80 steps each, ended after 15 minutes without activity.
cfg delegation.max_concurrent_children 3
cfg delegation.max_iterations 80
cfg delegation.child_timeout_seconds 900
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
# Test mode: chase an unanswered email after 3 hours instead of 3 days.
cfg plugins.entries.dealora.settings.follow_up_hours 3
cfg plugins.entries.dealora.settings.send_window always
cfg plugins.entries.dealora.settings.sender "Dora <dora@dealora.example>"
cfg plugins.entries.dealora.settings.idle_minutes 60      # "idle" event after an hour with nothing to do
cfg plugins.entries.dealora.settings.daily_cap_cny 10     # at the cap only prospect replies and the boss get through
cfg plugins.entries.dealora.settings.usd_cny 7.2
cfg plugins.entries.dealora.settings.low_water 5          # fewer ready-to-email companies than this: go find more
cfg plugins.entries.dealora.settings.max_workers 3

# Settings of the task-card architecture this replaces.
uncfg kanban.auto_decompose
uncfg kanban.auto_subscribe_on_create
uncfg kanban.max_in_progress
uncfg plugins.stream_reasoning_deltas
uncfg loops.max_ticks

# A local proxy in fake-IP mode (Clash) answers DNS with 198.18.0.0/15, which Hermes's
# URL safety check reads as an internal network. Declare the range only where DNS does that.
if python3 -c "import socket,ipaddress,sys; sys.exit(0 if ipaddress.ip_address(socket.gethostbyname('example.com')) in ipaddress.ip_network('198.18.0.0/15') else 1)" 2>/dev/null; then
  cfg security.fake_ip_ranges '["198.18.0.0/15"]'
fi

ENV_FILE="$HOME_DIR/.env"
touch "$ENV_FILE" && chmod 600 "$ENV_FILE"
if ! grep -q '^DEEPSEEK_API_KEY=.\+' "$ENV_FILE"; then
  [ -n "${DEEPSEEK_API_KEY:-}" ] || { echo "set DEEPSEEK_API_KEY for the first run" >&2; exit 1; }
  grep -v '^DEEPSEEK_API_KEY=' "$ENV_FILE" > "$ENV_FILE.tmp" || true
  printf 'DEEPSEEK_API_KEY=%s\n' "$DEEPSEEK_API_KEY" >> "$ENV_FILE.tmp"
  mv "$ENV_FILE.tmp" "$ENV_FILE" && chmod 600 "$ENV_FILE"
  say "DeepSeek key stored in $ENV_FILE"
fi

say "retiring the heartbeat and daily-review jobs (the plugin's scheduler does both now)"
for name in "[bot:$PROFILE] 心跳" "[bot:$PROFILE] 每日复盘"; do
  for id in $(job_id "$name"); do
    (cd /tmp && "$HERMES" -p "$PROFILE" cron remove "$id" >/dev/null)
  done
done
rm -f "$HOME_DIR/scripts/dealora_heartbeat.py"

say "buyer simulator tick (phase 1 test infrastructure, runs inside the gateway every minute)"
mkdir -p "$HOME_DIR/scripts"   # cron scripts must live inside the profile
sed "s#@REPO@#$REPO#" "$REPO/employee/scripts/dealora_simulator_tick.py" > "$HOME_DIR/scripts/dealora_simulator_tick.py"
if [ -z "$(job_id "dealora-simulator (test)")" ]; then
  (cd /tmp && "$HERMES" -p "$PROFILE" cron create "every 1m" --no-agent --script dealora_simulator_tick.py \
    --deliver local --name "dealora-simulator (test)" >/dev/null)
fi

say "host profile: the task board no longer starts workers for $PROFILE"
# kanban.dispatch_profiles is an allow-list; with only the host on it, the shared
# dispatcher never spawns a worker for an employee.
host_cfg kanban.dispatch_profiles '["default"]'
# The plugin used to run on the host too, only to release employees' due cards.
if [ "$(readlink "$HOME/.hermes/plugins/dealora" 2>/dev/null || true)" = "$REPO/plugin/dealora" ]; then
  (cd /tmp && "$HERMES" plugins disable dealora >/dev/null 2>&1) || true
  rm -f "$HOME/.hermes/plugins/dealora"
  (cd /tmp && "$HERMES" config unset plugins.entries.dealora >/dev/null 2>&1) || true
fi

say "reply webhook route on the host gateway"
SECRET_FILE="$HOME_DIR/plugin-data/dealora/webhook-secret"
mkdir -p "$(dirname "$SECRET_FILE")"
if [ ! -s "$SECRET_FILE" ]; then
  (umask 077 && openssl rand -hex 24 > "$SECRET_FILE")
fi
SECRET="$(cat "$SECRET_FILE")"
host_cfg platforms.webhook.enabled true
host_cfg platforms.webhook.extra.port 8644
host_cfg platforms.webhook.extra.host 127.0.0.1
host_cfg "platforms.webhook.extra.routes.$PROFILE-email-reply" \
  "{\"secret\": \"$SECRET\", \"signature\": \"generic\", \"profile\": \"$PROFILE\", \"prompt\": \"DEALORA_EMAIL_REPLY email_id={email_id} company_id={company_id}\"}"

# A conversation keeps the instructions it was created with. This asks every continuing one
# (the main session above all) to rebuild them from the current SOUL.md and skills on its next turn.
(cd /tmp && "$HERMES" -p "$PROFILE" sessions refresh-prompts >/dev/null 2>&1) || true

say "done: profile $PROFILE at $HOME_DIR"
if [ -e "$HOME_DIR/gateway.parked" ]; then
  say "the profile is parked: remove $HOME_DIR/gateway.parked before the gateway should serve it"
fi
