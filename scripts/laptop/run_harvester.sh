#!/usr/bin/env bash
# Level 2 · Fluent
# One harvest run on the laptop. Started by Windows Task Scheduler, or by hand.
# Bash, not Python: it only loads settings and picks the interpreter.
set -euo pipefail

MAX_RUN_SECONDS=480 # below the 10-minute schedule, so a stuck run can't block the next
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
STATE_DIR="$HOME/.local/state/traffic-harvester"
mkdir -p "$STATE_DIR"
exec >>"$STATE_DIR/harvester.log" 2>&1 # first, so a missing .env is logged too

set -a # export everything .env defines
# shellcheck source=/dev/null
source "$REPO_DIR/services/harvester/.env"
set +a

# DECISION: call the env's Python by path. Task Scheduler starts a non-interactive
# shell, where `conda activate` isn't available.
exec flock -n "$STATE_DIR/lock" timeout "$MAX_RUN_SECONDS" "$HARVESTER_PYTHON" -m harvester
