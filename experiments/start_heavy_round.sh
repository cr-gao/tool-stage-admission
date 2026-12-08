#!/bin/bash
# Requires a prepared GPU environment and verified model manifest; installs nothing.
set -euo pipefail
BASE=${BASE:-/root/autodl-tmp/hardware-investigation}
cd "$BASE/repo"
mkdir -p "$BASE/logs" "$BASE/artifacts"
export PATH="$BASE/venv/bin:$PATH"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
model_pid='';stage=real_environment_setup
status() { stage=$1; printf '{"stage":"%s","completed":0,"total":0,"exit_code":null}\n' "$stage" > "$BASE/artifacts/supervisor-status.json"; }
cleanup() {
 rc=$?;trap - EXIT
 [ -z "$model_pid" ] || kill -- "-$model_pid" 2>/dev/null || true
 if [ "$rc" != 0 ]; then
  # Preserve detailed runner failure/counts, but turn timeout/stale state into failure.
  python - "$BASE/artifacts/supervisor-status.json" "$stage" "$rc" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1])
try:s=json.loads(p.read_text())
except (OSError,ValueError):s={'stage':sys.argv[2]}
if s.get('exit_code') is None:s['exit_code']=int(sys.argv[3])
p.write_text(json.dumps(s))
PY
 fi
}
trap cleanup EXIT
trap 'exit 130' TERM INT
status real_environment_setup
python -c 'import torch; assert torch.cuda.is_available(), "GPU mode required to launch experiments"'
python -m pip check
status real_model_verification
python - "$BASE" <<'PY'
import hashlib,json,sys
from pathlib import Path
base=Path(sys.argv[1]);manifest=json.loads((base/'artifacts/model-revision.json').read_text())
for row in manifest['files']:
 path=base/'model'/row['Path'];h=hashlib.sha256()
 with path.open('rb') as f:
  for block in iter(lambda:f.read(8*1024*1024),b''):h.update(block)
 if h.hexdigest()!=row['Sha256']:raise RuntimeError('Model hash mismatch: '+str(path))
PY
python -m pip freeze > "$BASE/artifacts/multistep-environment.txt"
status real_unit_tests
python -m pytest -q tests/test_real_sessions.py
status real_worker_validation
python -m experiments.worker_smoke --base "$BASE"
status real_model_start
setsid vllm serve "$BASE/model" --served-model-name qwen3-8b --host 127.0.0.1 --port 8000 --max-model-len 16384 --max-num-seqs 64 --gpu-memory-utilization .85 --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 --default-chat-template-kwargs '{"enable_thinking": false}' --enable-prefix-caching > "$BASE/logs/heavy-vllm.log" 2>&1 &
model_pid=$!;export EXPERIMENT_MODEL_PID="$model_pid"
for i in $(seq 1 180); do
 curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1 && break
 kill -0 "$model_pid" 2>/dev/null || { echo 'Model server exited'; exit 1; }
 sleep 5
done
curl -fsS http://127.0.0.1:8000/health
status real_context_validation
python -m experiments.context_budget
status real_sessions
timeout 21600 python -u -m experiments.run_heavy_round --base "$BASE" > "$BASE/logs/heavy-round.log" 2>&1
