#!/bin/bash
# Usage: restart_executor.sh <k> <k_max>
pkill -f "agentserve executor"
for i in $(seq 1 20); do pgrep -f "agentserve executor" > /dev/null || break; sleep 1; done
pkill -9 -f "agentserve executor" 2>/dev/null
setsid nohup python -m agentserve executor --k "$1" --k-max "$2" --port 8100 > /root/autodl-tmp/logs/executor.log 2>&1 < /dev/null &
sleep 5; curl -s --max-time 3 http://127.0.0.1:8100/stats; echo
