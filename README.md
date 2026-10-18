# agentserve: measuring tool-stage admission control for LLM agent serving

Course project (CS 395T, Fall 2026).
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
tests/                   26 unit tests (pytest); no GPU needed
```

## Reproduce (single Linux box with one GPU)

```bash
uv venv .venv --python 3.10 && source .venv/bin/activate && uv pip install -e ".[dev]" vllm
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

Each run writes `requests.csv` (one row per request) and `manifest.json` (arguments, summary,
monitor data). `figures` writes `summary.csv`, `latency_vs_k.png` or `grid.png`, and one
`timeline_*.png` per run.

## Definitions

- Latency is measured from scheduled arrival, so admission waits for N and K are included.
- `tool_fraction` = total tool execution time / (total LLM time + total tool execution time).
- `goodput_rps` = correct requests finishing within the SLO per second of run span.
- `engine_idle_frac` = fraction of 200 ms samples with `vllm:num_requests_running == 0`.
- `cpu_cores_used` = cgroup `usage_usec` delta / run duration; `nr_throttled` = throttled quota periods.

## Results data and figures

Raw run outputs (`runs/`) and rendered figures (`figures/`) are kept off `main` on the `results`
branch of this repository, e.g.
`https://raw.githubusercontent.com/cr-gao/tool-stage-admission/results/figures/grid1_large_r20/grid.png`.
