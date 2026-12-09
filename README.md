# agentserve: measuring tool-stage admission control for LLM agent serving

Course project (CS 395T, Fall 2026).
Final presentation story, configurations, evidence and limitations: [docs/final_pre_guide.md](docs/final_pre_guide.md).
Hardware findings and next experiment: [docs/EXPERIMENT_LOG.md](docs/EXPERIMENT_LOG.md).
Plan: `docs/PLAN.md`. Every run is logged in `docs/EXPERIMENT_LOG.md`. Prior-work notes: `docs/research/`.

## What it measures

A LangGraph ReAct agent calls Qwen3-8B on vLLM (GPU) and executes tools in a separate
tool-executor service (CPU). Two admission knobs are independent:

- `N` (global cap): maximum in-flight agent requests, enforced in the load generator.
- `K` (tool-stage limit): maximum concurrent tool executions, enforced by a FIFO limiter in the executor.

Per request we record arrival, admission, LLM time, tool queue time, tool execution time,
end-to-end latency, and correctness against a reference answer. Per run we record vLLM
`num_requests_running/waiting` (engine idle fraction) and cgroup CPU usage and throttling.

## Layout

```
agentserve/executor.py   ToolPool (anyio CapacityLimiter(K) + spawn ProcessPoolExecutor) and FastAPI app
agentserve/tools.py      sql_query (SQLite) and run_python (pandas on a CSV), run inside pool workers
agentserve/workloads.py  fixtures (TPC-H SF0.01 SQLite, events_{small,medium,large}.csv), task templates, answer check
agentserve/agent.py      create_agent wrapper; tools are httpx calls to the executor; per-request accounting
agentserve/loadgen.py    open-loop Poisson arrivals, global cap N, run summary
agentserve/monitor.py    vLLM /metrics + cgroup cpu.stat sampler
agentserve/analysis.py   collect_runs, latency-vs-K, stage breakdown, N x K heatmaps
agentserve/__main__.py   CLI: fixtures | executor | run | figures
experiments/             sweep_k.sh, sweep_n.sh, grid.sh and process-management scripts for the remote box
tests/                   unit tests (pytest); no GPU needed
```

## Reproduce (single Linux box with one GPU)

```bash
uv venv .venv --python 3.12 && source .venv/bin/activate && uv pip install -e ".[dev]" vllm
pytest -q

# 1. model server
vllm serve Qwen/Qwen3-8B --served-model-name qwen3-8b --port 8000 --max-model-len 16384 --max-num-seqs 128 \
  --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 \
  --default-chat-template-kwargs '{"enable_thinking": false}' --enable-prefix-caching

# 2. fixtures and tool executor
python -m agentserve fixtures --root fixtures
python -m agentserve executor --k 64 --k-max 64 --port 8100 &

# 3. one run: family lookup|analysis, scale small|medium|large (analysis only)
python -m agentserve run --root fixtures --family analysis --scale large \
  --n-requests 200 --rate 20 --n-cap 32 --k 16 --out runs/example

# 4. sweeps and figures
bash experiments/grid.sh analysis large 20 200 grid1 "32 48 64" "16 20 24 32 64"
python -m agentserve figures --runs runs/grid1 --out figures/grid1
```

For the pinned hardware experiment environment, use the instructions below; the generic setup above does not pin tool CPU cost across pandas versions.

Instrumented runs additionally save `requests.jsonl`, `samples.jsonl`, and `tasks.json`.
Each run writes `requests.csv` (one row per request) and `manifest.json` (arguments, summary,
monitor data). `figures` writes `summary.csv`, `latency_vs_k.png` or `grid.png`, and one
`timeline_*.png` per run.

## Definitions

- `scheduled_latency_s` includes generator lag plus N and K admission waits.
- Legacy `latency_s` and CLI manifest quantiles start at actual generator wakeup; they omit generator lag. The mixed-round analysis explicitly uses scheduled latency.
- `tool_fraction` = total tool execution time / (total LLM time + total tool execution time).
- `goodput_rps` = correct requests finishing within the SLO per second of run span.
- `engine_idle_frac` = fraction of 200 ms samples with `vllm:num_requests_running == 0`.
- `cpu_cores_used` = cgroup `usage_usec` delta / run duration; `nr_throttled` = throttled quota periods.

## Results data and figures

Raw run outputs (`runs/`) and rendered figures (`figures/`) are kept off `main` on the `results`
branch of this repository, e.g.
`https://raw.githubusercontent.com/cr-gao/tool-stage-admission/results/figures/grid1_large_r20/grid.png`.

## Reproduce the hardware experiments

Use Linux x86_64 / Python 3.12 and a compatible NVIDIA driver. These commands
assume this checkout is `$BASE/repo`, the verified Qwen3-8B model is `$BASE/model`,
and the generated fixtures are `$BASE/fixtures`. The package lock is specific
to this experiment environment; it is not a general project dependency policy.

```bash
export BASE=/root/autodl-tmp/hardware-investigation
cd "$BASE/repo"
python3.12 -m venv "$BASE/venv"
"$BASE/venv/bin/python" -m pip install -r experiments/hardware-requirements.txt
"$BASE/venv/bin/python" -m pip check
# Isolate the older parser in the executor; keep the serving environment intact.
"$BASE/venv/bin/python" -m pip install --no-deps --target "$BASE/diagnostics/pandas233" pandas==2.3.3 pytz==2025.2
"$BASE/venv/bin/python" -m agentserve fixtures --root "$BASE/fixtures"
"$BASE/venv/bin/python" experiments/hardware_probe.py --out "$BASE/artifacts/capabilities.json"
bash experiments/reproduce_pandas.sh
bash experiments/run_mixed_round.sh
```

The parser comparison writes a fresh `runs/pandas_reproduction` directory;
set `OUT` to a new path to repeat it. Existing run directories are preserved.

Obtain the model from the official Qwen3-8B repository and record the exact
revision and file hashes. The results payload preserves the revisions/hashes
used in the completed runs. Model weights are not included in Git.
The launchers set native thread limits before importing libraries and shut down
their own services on completion. They do not release the rented instance.
Run only one service-owning launcher at a time.

`run_mixed_round.sh` defaults reproduce round 1: N48, 20 requests/s, K64/K20,
two seeds, 160 warmup and 400 measured requests, 40-request heavy/light blocks.
It refuses to overwrite its output. `BASE`, `OUT`, `SEEDS`, `REQUESTS`,
`WARMUP_REQUESTS`, `RATE`, `N_CAP`, and `BLOCK` are configurable. Mixed request
counts must be divisible by twice BLOCK. Larger protocols remain planned;
see the experiment log before selecting parameters.

```bash
# Parser benchmark: run each variant in an otherwise idle environment.
"$BASE/venv/bin/python" experiments/benchmark_parser.py "$BASE/fixtures/events_large.csv" --out modern-parser.json
PYTHONPATH="$BASE/diagnostics/pandas233" "$BASE/venv/bin/python" experiments/benchmark_parser.py "$BASE/fixtures/events_large.csv" --out legacy-parser.json
# Analyze downloaded round 1 (includes per-class CSV and a seed-1 timeline).
python experiments/analyze_mixed_round.py runs/mixed_20261207/runs/mixed_round1
```

For long jobs, run the existing local listener rather than polling:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\experiments\watch_hardware.ps1 -Port 54802
```

The listener targets the current AutoDL endpoint/base directory. Enter the SSH
password interactively, keep the window awake, and return after its notification.
It cannot invoke Codex automatically; closing it does not stop remote jobs.


## Controlled heavy-workflow confirmation

The retained December workflow uses scaled public payments rows and fixed,
validated Python operations, with two real LLM interpretation calls per session.
It is not autonomous-agent benchmark accuracy. The long runs measure overload
and queue growth; see `docs/EXPERIMENT_LOG.md` for paired findings and limitations.

Prepare the pinned environment above (including scipy), an RTX-compatible GPU,
and a local Qwen3-8B model. Place the model file-hash manifest from the results
payload at `$BASE/artifacts/model-revision.json`; the launcher verifies every
listed model file and fails if hashes differ. The metadata identifies the exact
model source/file revisions. No model weights or benchmark inputs are committed.
The per-session worker requires Linux root to enter chroot and immediately drop
UID/GID; the AST checks are not a secure sandbox for hostile arbitrary programs.
Run this only in the isolated experiment container. It uses read-only shared input
hardlinks and never drops host caches.

```bash
export BASE=/root/autodl-tmp/hardware-investigation
cd "$BASE/repo"
"$BASE/venv/bin/python" -m experiments.prepare_heavy_inputs "$BASE/real_tasks"
# Initial size calibration and short paired sweep; requires GPU mode.
nohup bash experiments/start_heavy_round.sh > "$BASE/logs/heavy-supervisor.log" 2>&1 < /dev/null &
# After that run completes, freeze its chosen data and settings for confirmation:
export CONFIRM_FROM="$BASE/runs/heavy_workflow_<completed-pilot-timestamp>"
nohup bash experiments/start_heavy_round.sh > "$BASE/logs/heavy-confirmation-supervisor.log" 2>&1 < /dev/null &
```

Use an existing pinned `real_tasks` directory instead of downloading over it.
Create `$BASE/logs` before shell redirection on a fresh machine. Do not run both
launches together. The launcher starts/stops its own model service; it never
changes the rental mode or provisions a GPU. The confirmation writes a new run
directory and a frozen plan before execution. It performs 21 stages: warmup,
six five-minute high-load pairs, three lower-load pairs and one unprofiled pair.
Its gate requires correct tool-output invariants, no session/tool errors, at least
five of six high-load p95 improvements, median improvement >=5%, median completion
rate regression <=2%, and an unprofiled improvement. The six-run statistics are
exploratory paired-run evidence, not independent per-request inference.

Results extraction works in CPU-only mode and imports no torch/vLLM:

```bash
python -m experiments.export_heavy_round "$BASE/runs/<completed-confirmation>" "$BASE/artifacts/<new-compact-directory>"
# On a local machine with numpy/pandas/matplotlib, after copying the export:
python -m experiments.analyze_heavy_confirmation <compact-directory> --figures <figure-directory>
```

Keep the executed environment/model metadata beside the export. The compact
export keeps per-session scalar records and ~1 Hz cgroup samples, including both
endpoints; full prompts and high-rate process records remain on the experiment
host. `analysis.json` and the PNG/PDF figure are derived locally. CPU time and wall
time overlap and must not be added; PSI and throttled-period percentages also
have different denominators. Current listener endpoint:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\experiments\watch_hardware.ps1 -Port 53717
```
