#!/bin/bash
# Stop every sweep/grid driver and in-flight run; leaves the executor and vLLM alone.
pkill -f "experiments/grid.sh"; pkill -f "experiments/sweep_k.sh"; pkill -f "experiments/sweep_n.sh"; pkill -f "agentserve run"
sleep 2
echo "drivers left: $(pgrep -fc 'experiments/(grid|sweep_k|sweep_n).sh') runs left: $(pgrep -fc 'agentserve run')"
