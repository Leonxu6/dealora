#!/bin/bash
# Run the Hermes gateway in the foreground and start it again whenever it exits.
#
# The gateway is not installed as a background service yet, so this is how the employee stays up
# during a validation run: one terminal tab, this script, and the Mac kept awake for as long as
# the script runs (caffeinate; a closed lid still sleeps). Ctrl-C stops it for good.
#
#     bash employee/scripts/run_gateway.sh
#
# Every start and exit is written to ~/.hermes/logs/dealora-gateway-runs.log with the time, so a
# report can show when the gateway was down.

HERMES="${HERMES:-hermes}"
LOG="$HOME/.hermes/logs/dealora-gateway-runs.log"
mkdir -p "$(dirname "$LOG")"

stamp() { date "+%Y-%m-%dT%H:%M:%S%z"; }
trap 'echo "$(stamp) stopped by hand" | tee -a "$LOG"; exit 0' INT TERM

cd /tmp || exit 1          # never start it inside a project folder: its tools would run there
caffeinate -i -w $$ &      # no idle sleep while this script is alive

while true; do
    echo "$(stamp) gateway starting" | tee -a "$LOG"
    "$HERMES" gateway run -v
    code=$?
    echo "$(stamp) gateway exited with $code; starting again in 5s" | tee -a "$LOG"
    sleep 5
done
