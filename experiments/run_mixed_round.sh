#!/bin/bash
set -euo pipefail
BASE=${BASE:-/root/autodl-tmp/hardware-investigation}
cd "$BASE/repo"
export PATH="$BASE/venv/bin:$PATH"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
OUT=${OUT:-"$BASE/runs/mixed_round1"}
mkdir -p "$BASE/runs" "$BASE/logs" "$BASE/artifacts"
mkdir "$OUT"
model_pid=''; executor_pid=''; stage=mixed_start
status() { stage=$1; printf '{"stage":"%s","exit_code":null}\n' "$stage" > "$BASE/artifacts/supervisor-status.json"; }
cleanup() {
 rc=$?; trap - EXIT
 for pid in "$executor_pid" "$model_pid"; do [ -z "$pid" ] || kill -- "-$pid" 2>/dev/null || true; done
 printf '{"stage":"%s","exit_code":%s}\n' "$stage" "$rc" > "$BASE/artifacts/supervisor-status.json"
}
trap cleanup EXIT
trap 'exit 130' TERM INT
status mixed_model_start
setsid vllm serve "$BASE/model" --served-model-name qwen3-8b --host 127.0.0.1 --port 8000 --max-model-len 16384 --max-num-seqs 128 --gpu-memory-utilization 0.85 --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 --default-chat-template-kwargs '{"enable_thinking": false}' --enable-prefix-caching > "$BASE/logs/mixed-vllm.log" 2>&1 &
model_pid=$!
setsid env PYTHONPATH="$BASE/diagnostics/pandas233" python -m agentserve executor --k 64 --k-max 64 --port 8100 > "$BASE/logs/mixed-executor.log" 2>&1 &
executor_pid=$!
for port in 8000 8100; do
 path=health; [ "$port" != 8100 ] || path=stats
 for i in $(seq 1 180); do curl -fsS "http://127.0.0.1:$port/$path" >/dev/null 2>&1 && break; sleep 5; done
 curl -fsS "http://127.0.0.1:$port/$path"
done
PYTHONPATH="$BASE/diagnostics/pandas233" python -c 'import pandas,numpy; print(pandas.__version__,numpy.__version__)' > "$OUT/executor-versions.txt"
sha256sum "$BASE/fixtures/events_small.csv" "$BASE/fixtures/events_large.csv" > "$OUT/fixture-sha256.txt"
python -m pip freeze > "$OUT/environment.txt"
for seed in ${SEEDS:-0 1}; do
 patterns='heavy shuffled bursty'; [ "$((seed % 2))" != 1 ] || patterns='bursty shuffled heavy'
 for pattern in $patterns; do
  order='64 20'; [ "$((seed % 2))" != 1 ] || order='20 64'
  for k in $order; do
   tag="${pattern}_s${seed}_K${k}"
   status "mixed_warmup_$tag"
   timeout 900 python -m experiments.mixed_workload --fixtures "$BASE/fixtures" --pattern "$pattern" --seed "$seed" --k "$k" --requests "${WARMUP_REQUESTS:-160}" --rate "${RATE:-20}" --n-cap "${N_CAP:-48}" --block "${BLOCK:-40}" --out "$OUT/warmup_$tag" > "$BASE/logs/mixed_warmup_$tag.log" 2>&1
   status "mixed_measure_$tag"
   timeout 900 python experiments/capture_resources.py --out "$OUT/telemetry_$tag" -- python -m experiments.mixed_workload --fixtures "$BASE/fixtures" --pattern "$pattern" --seed "$seed" --k "$k" --requests "${REQUESTS:-400}" --rate "${RATE:-20}" --n-cap "${N_CAP:-48}" --block "${BLOCK:-40}" --out "$OUT/$tag" > "$BASE/logs/mixed_$tag.log" 2>&1
  done
 done
done
status mixed_round1_complete
