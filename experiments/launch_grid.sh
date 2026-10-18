#!/bin/bash
# Clean launch of one grid: stops stray drivers/runs, removes a stale output dir, starts grid.sh detached.
# Usage: launch_grid.sh <family> <scale|-> <rate> <n_requests> <tag> "<N list>" "<K list>"
set -e
cd "$(dirname "$0")/.."
bash experiments/kill_runs.sh
rm -rf "${RUNS:-/root/autodl-tmp/runs}/$5"
sleep 5
curl -s --max-time 3 http://127.0.0.1:8100/stats; echo
setsid nohup bash experiments/grid.sh "$@" > "/root/autodl-tmp/logs/$5.log" 2>&1 < /dev/null &
sleep 10
grep -E "^===" "/root/autodl-tmp/logs/$5.log" | tail -1
echo "drivers: $(pgrep -fc 'experiments/grid.sh') runs: $(pgrep -fc 'agentserve run')"
