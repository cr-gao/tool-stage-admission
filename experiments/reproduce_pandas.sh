#!/bin/bash
set -euo pipefail
BASE=${BASE:-/root/autodl-tmp/hardware-investigation}
mkdir -p "$BASE/artifacts" "$BASE/logs" "$BASE/diagnostics" "$BASE/runs"
OUT=${OUT:-"$BASE/runs/pandas_reproduction"}
mkdir "$OUT"
cd "$BASE/repo"
export PATH="$BASE/venv/bin:$PATH"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
model_pid=''; executor_pid=''; stage=reproduction_start
status() { stage=$1; printf '{"stage":"%s","exit_code":null}\n' "$stage" > "$BASE/artifacts/supervisor-status.json"; }
cleanup() {
 rc=$?; trap - EXIT
 for pid in "$executor_pid" "$model_pid"; do [ -z "$pid" ] || kill -- "-$pid" 2>/dev/null || true; done
 printf '{"stage":"%s","exit_code":%s}\n' "$stage" "$rc" > "$BASE/artifacts/supervisor-status.json"
}
trap cleanup EXIT
trap 'exit 130' TERM INT
status reproduction_model_start
setsid vllm serve "$BASE/model" --served-model-name qwen3-8b --host 127.0.0.1 --port 8000 --max-model-len 16384 --max-num-seqs 128 --gpu-memory-utilization 0.85 --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 --default-chat-template-kwargs '{"enable_thinking": false}' --enable-prefix-caching > "$BASE/logs/reproduction-vllm.log" 2>&1 &
model_pid=$!
for i in $(seq 1 180); do curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1 && break; sleep 5; done
curl -fsS http://127.0.0.1:8000/health
for variant in modern legacy; do
 if [ "$variant" = legacy ]; then pdpath="$BASE/diagnostics/pandas233"; else pdpath=''; fi
 status "reproduction_${variant}_executor"
 PYTHONPATH="$pdpath" python -c 'import pandas; print(pandas.__version__,pandas.__file__)' > "$BASE/diagnostics/${variant}-version.txt"
 setsid env PYTHONPATH="$pdpath" python -m agentserve executor --k 64 --k-max 64 --port 8100 > "$BASE/logs/reproduction-${variant}-executor.log" 2>&1 &
 executor_pid=$!
 for i in $(seq 1 30); do curl -fsS http://127.0.0.1:8100/stats >/dev/null 2>&1 && break; sleep 2; done
 curl -fsS http://127.0.0.1:8100/stats
 for seed in 0 1; do
  order='64 20'; [ "$seed" != 1 ] || order='20 64'
  for k in $order; do
   tag="repro_${variant}_s${seed}_K${k}"
   status "warmup_$tag"
   timeout 900 python -m agentserve run --root "$BASE/fixtures" --family analysis --scale large --n-tasks 10 --seed "$seed" --n-requests 128 --rate 20 --n-cap 48 --k "$k" --out "$OUT/warmup_$tag" > "$BASE/logs/warmup_$tag.log" 2>&1
   status "measure_$tag"
   timeout 900 python -m agentserve run --root "$BASE/fixtures" --family analysis --scale large --n-tasks 10 --seed "$seed" --n-requests 200 --rate 20 --n-cap 48 --k "$k" --out "$OUT/$tag" > "$BASE/logs/$tag.log" 2>&1
  done
 done
 kill -- "-$executor_pid"
 wait "$executor_pid" || true
 executor_pid=''
 sleep 3
done
status reproduction_complete
