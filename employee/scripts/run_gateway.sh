#!/bin/bash
# Run the Hermes gateway in the foreground and start it again whenever it exits.
#
# This is how the employee stays up without a background service: one terminal tab, this script,
# and on a Mac the computer kept awake for as long as the script runs (caffeinate; a closed lid
# still sleeps). Ctrl-C stops it for good.
#
#     bash employee/scripts/run_gateway.sh
#
# Every start and exit is written to $HERMES_HOME/logs/dealora-gateway-runs.log (HERMES_HOME
# defaults to ~/.hermes) with the time, so a report can show when the gateway was down.

HERMES="${HERMES:-hermes}"
LOG="${HERMES_HOME:-$HOME/.hermes}/logs/dealora-gateway-runs.log"
mkdir -p "$(dirname "$LOG")"

stamp() { date "+%Y-%m-%dT%H:%M:%S%z"; }
child=""
# Stopped (Ctrl-C here, or `dealora stop`): stop the gateway too, and wait for it to finish.
trap 'echo "$(stamp) stopped by hand" | tee -a "$LOG"; [ -n "$child" ] && kill "$child" 2>/dev/null && wait "$child" 2>/dev/null; exit 0' INT TERM

cd /tmp || exit 1          # never start it inside a project folder: its tools would run there
if command -v caffeinate >/dev/null 2>&1; then
    caffeinate -i -w $$ &  # macOS: no idle sleep while this script is alive
fi

while true; do
    echo "$(stamp) gateway starting" | tee -a "$LOG"
    "$HERMES" gateway run -v &
    child=$!
    wait "$child"
    code=$?
    echo "$(stamp) gateway exited with $code; starting again in 5s" | tee -a "$LOG"
    sleep 5
done
