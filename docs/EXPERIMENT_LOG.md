# Experiment log

One entry per run or setup step. Fields: why, which changes, exact commands, result, conclusion.

## 2026-10-17 — Rented box provisioning (pro6000)

**Why:** local box (WSL2, 8 GB VRAM) cannot hold Qwen3-8B; live runs need a dedicated GPU.

**Changes:** none in code. Added ssh alias `pro6000` in ~/.ssh/config; installed local ed25519 key.

**Box facts (ssh pro6000):**
- NVIDIA RTX PRO 6000 Blackwell Server Edition, 97887 MiB, compute capability 12.0, driver 595.71.05, CUDA 13.2 driver, /usr/local/cuda-12.8 toolkit.
- 2x Xeon Platinum 8470Q visible (208 logical CPUs, 2 NUMA nodes) but container cgroup `cpu.max = 2200000 100000` => 22-CPU quota; `cpuset.cpus.effective = 0-207` (quota, not pinned cores). memory.max = 110 GB.
- Disk: / 30 GB overlay, /root/autodl-tmp 100 GB (all envs, models, logs go there).
- Ubuntu 22.04.5, kernel 5.15.0-78. No python3/conda in base image. huggingface.co and pypi.org reachable directly; github needs `source /etc/network_turbo`.

**Commands:** `/root/autodl-tmp/setup.sh` (installs uv, Python 3.12, venv at /root/autodl-tmp/venv with vllm + langgraph/langchain/fastapi/pandas/duckdb; downloads Qwen/Qwen3-8B to /root/autodl-tmp/models/Qwen3-8B). Logs: /root/autodl-tmp/logs/setup.log, download.log.

**Result:** first attempt failed: `uv python install 3.12` through `/etc/network_turbo` (AutoDL GitHub proxy) truncated the download 3 times (~20 min lost); also `pkill -f setup.sh` matched the ssh session itself and dropped it. Second attempt succeeded: system Python 3.10 via apt, `UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple`, no proxy. Model download via hf-mirror failed once with 401 from the xet CAS server; `HF_HUB_DISABLE_XET=1` fixed it (~10 MB/s).
Final state: /root/autodl-tmp/venv has torch 2.13.0+cu130, vllm 0.31.0, CUDA visible; /root/autodl-tmp/models/Qwen3-8B complete (5 safetensors shards, 16 GB). Scripts: setup2.sh, download.sh, serve.sh.

**Conclusion:** on this box never route pip/HF through network_turbo; use tuna + hf-mirror with xet disabled.

**Caveat to disclose in reports:** the CPU budget is a 22-core cgroup quota spread over 208 hardware threads, not 22 dedicated cores. Throttling under quota behaves differently from core contention; the CPU-isolation ablation must use taskset/cpuset within the quota and say so.

## 2026-10-17 — vLLM + Qwen3-8B smoke test (pro6000)

**Why:** confirm the hermes tool-call parser works with Qwen3-8B before building the agent on it (known vLLM issues #17790, #19056).

**Changes:** none in code. Server script /root/autodl-tmp/serve.sh.

**Commands:**
```
vllm serve /root/autodl-tmp/models/Qwen3-8B --served-model-name qwen3-8b --host 127.0.0.1 --port 8000 \
  --max-model-len 16384 --max-num-seqs 128 --gpu-memory-utilization 0.85 \
  --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3 \
  --default-chat-template-kwargs '{"enable_thinking": false}' --enable-prefix-caching
```
Then an OpenAI-client script: system prompt with two tables, tools sql_query + final_answer, two turns (tool call, fake tool result, expect final_answer), temperature=0, seed=0; plus one plain 200-token generation.

**Result:**
- Server ready 200 s after launch. KV cache 63.6 GiB = 463,184 tokens; max concurrency at 16k tokens/request 28.27x.
- Turn 1: 0.51 s, finish_reason=tool_calls, 282 prompt / 37 completion tokens, tool_calls=[sql_query "SELECT COUNT(*) FROM orders WHERE o_totalprice > 300000;"], content None, reasoning None (thinking off).
- Turn 2: 0.29 s, tool_calls=[final_answer value=1234].
- Plain: 171 tokens in 2.00 s = 86 tok/s single-stream.

**Conclusion:** hermes parser + qwen3 reasoning parser work non-streaming with thinking disabled; the ReAct loop can be built on this configuration. Single-stream LLM turn for a short tool call is ~0.3-0.5 s, so tool work in the tens-of-ms range will be a small fraction of request time (consistent with the proposal's Amdahl worry; the heavy fixture must be sized accordingly).

## 2026-10-17 — First end-to-end smoke runs (pro6000)

**Why:** confirm the whole harness (open-loop generator -> LangGraph agent -> vLLM, tool calls -> executor service with K) works and measure the unloaded tool-time fraction phi per family.

**Changes:** initial harness: `agentserve/{executor,tools,workloads,agent,loadgen,analysis,__main__}.py`, 24 unit tests passing locally and on the box. Fixtures: TPC-H SF0.01 in SQLite (12 MB, decimal columns stored as REAL), events_{small,medium,large}.csv = 50k / 500k / 5M rows (1 MB / 10 MB / 103 MB).

**Commands (on pro6000, venv active, vLLM up as in the smoke test, executor `python -m agentserve executor --k 4 --k-max 32 --port 8100`):**
```
python -m agentserve run --root /root/autodl-tmp/fixtures --family lookup --n-tasks 5 --n-requests 5 --rate 1 --n-cap 8 --k 4 --out /root/autodl-tmp/runs/smoke_lookup
python -m agentserve run --root /root/autodl-tmp/fixtures --family analysis --scale small --n-tasks 3 --n-requests 3 --rate 1 --n-cap 8 --k 4 --out /root/autodl-tmp/runs/smoke_analysis_small
python -m agentserve run --root /root/autodl-tmp/fixtures --family analysis --scale large --n-tasks 3 --n-requests 3 --rate 1 --n-cap 8 --k 4 --out /root/autodl-tmp/runs/smoke_analysis_large
```

**Result (all answers correct, 2 LLM calls + 1 tool call per request, no errors):**

| run | latency p50 | LLM s | tool exec s | tool queue s | phi |
|---|---|---|---|---|---|
| lookup (TPC-H) | 0.61 | 0.53-0.65 | 0.004-0.010 | 0.0001 | 0.9% |
| analysis small (1 MB) | 0.85 | 0.70-0.96 | 0.027-0.029 | 0.0001 | 3.2% |
| analysis large (103 MB) | 2.29 | 0.70-0.95 | 1.34-1.42 | 0.0001 | 62% |

First lookup attempt crashed: DuckDB exported DECIMAL columns to SQLite as TEXT, so task answers were strings. Fixed by casting DECIMAL to DOUBLE before export (test added).

**Conclusion:** the pipeline works and the fixture sizes bracket phi from ~1% to ~62% unloaded. Large-fixture tool time is dominated by parsing a 103 MB CSV (~1.4 s CPU), which is the heavy regime the proposal needs.

## 2026-10-17 — sweep1: K sweep, analysis/large, rate 4 req/s, N=64 (pro6000)

**Why:** first loaded run; see whether K changes end-to-end latency at all and in which direction.

**Changes:** `experiments/sweep_k.sh` added.

**Commands:** `bash experiments/sweep_k.sh analysis large 4 64 60 sweep1_large_r4_N64 1 2 4 8 16 32` (10 tasks cycled, 60 requests per K, Poisson rate 4, global cap 64, seed 0). Log: /root/autodl-tmp/logs/sweep1.log.

**Result:** 60/60 correct and 0 errors at every K. Figures: figures/sweep1/.

| K | p50 s | p95 s | goodput req/s (SLO 10 s) | mean tool queue s | mean tool exec s | mean LLM s |
|---|---|---|---|---|---|---|
| 1 | 33.57 | 64.15 | 0.10 | 31.43 | 1.38 | 1.10 |
| 2 | 13.75 | 24.22 | 0.46 | 11.29 | 1.38 | 1.10 |
| 4 | 3.96 | 6.15 | 2.55 | 1.58 | 1.41 | 1.10 |
| 8 | 2.36 | 3.42 | 3.02 | 0.0001 | 1.41 | 1.10 |
| 16 | 2.37 | 3.44 | 3.01 | 0.0001 | 1.44 | 1.10 |
| 32 | 2.41 | 3.44 | 3.02 | 0.0001 | 1.43 | 1.10 |

**Conclusion:** at 4 req/s the tool stage needs K >= 8 (offered tool load = 4 x 1.4 s = 5.6 busy workers); below that the tool queue dominates latency, above that K has no effect. Tool exec time stays 1.38-1.44 s and LLM time 1.10 s across all K, so no CPU interference is visible at this rate (demand ~6 of 22 quota cores). This is only the "K too small" side; the interference side needs higher load (sweep2).

## 2026-10-17 — sweep2 (K at 10 req/s) and sweep3 (N at 10 req/s), analysis/large (pro6000)

**Why:** sweep1 showed no CPU interference at 4 req/s; raise load to 10 req/s and add the "tune N only" control (K = k_max = 32, effectively unlimited).

**Changes:** `experiments/sweep_n.sh` added.

**Commands:**
```
bash experiments/sweep_k.sh analysis large 10 64 100 sweep2_large_r10_N64 8 16 32
bash experiments/sweep_n.sh analysis large 10 32 100 sweep3_large_r10_K32 8 16 32
```

**Result:** 100/100 correct, 0 errors in every run. Figures: figures/sweep2_large_r10_N64/, figures/sweep3_large_r10_K32/.

| run | N | K | p50 s | p95 s | goodput | tool queue s | tool exec s | LLM s |
|---|---|---|---|---|---|---|---|---|
| sweep2 | 64 | 8 | 5.28 | 8.25 | 4.95 | 2.79 | 1.45 | 1.12 |
| sweep2 | 64 | 16 | 2.45 | 3.53 | 6.59 | 0.002 | 1.47 | 1.13 |
| sweep2 | 64 | 32 | 2.43 | 3.53 | 6.59 | 0.0001 | 1.46 | 1.13 |
| sweep3 | 8 | 32 | 11.58 | 20.27 | 1.21 | 0.0001 | 1.43 | 1.10 |
| sweep3 | 16 | 32 | 4.18 | 6.45 | 5.41 | 0.0001 | 1.43 | 1.11 |
| sweep3 | 32 | 32 | 2.46 | 3.55 | 6.59 | 0.0001 | 1.49 | 1.13 |

**Conclusion:** at 10 req/s a tuned N (32) with unlimited tool stage and a large N with K >= 16 are indistinguishable (p50 2.43-2.46, p95 3.53-3.55). Tool exec inflates only 1.38 -> 1.43-1.49 s and LLM 1.10 -> 1.13 s, so CPU demand (~14 of 22 quota cores plus vLLM) is still below saturation. The N-only control confirms the global cap alone buys the same latency when it is tuned. Goodput numbers from 100-request runs include the ramp-down tail and are not capacity estimates.

## 2026-10-17 — sweep4 (K at 20 req/s) and sweep5 (N at 20 req/s), analysis/large (pro6000)

**Why:** push CPU demand (20 x 1.4 s = 28 busy workers) past the 22-core cgroup quota to see whether CPU interference appears and whether K or N removes it.

**Changes:** none in harness semantics; the run-time sampler (vLLM gauges + cgroup cpu.stat) landed mid-sweep, so only the last run (sweep5 N64) has monitor fields.

**Commands:**
```
bash experiments/sweep_k.sh analysis large 20 64 200 sweep4_large_r20_N64 32 16 8
bash experiments/sweep_n.sh analysis large 20 32 200 sweep5_large_r20_K32 16 32 64
```

**Result:** 200/200 correct, 0 errors in every run. Figures: figures/sweep4_large_r20_N64/, figures/sweep5_large_r20_K32/. Unloaded reference: tool exec 1.38-1.45 s, LLM 1.10 s.

| run | N | K | p50 s | p95 s | tool queue s | tool exec s | LLM s | CPU cores | throttled | engine idle |
|---|---|---|---|---|---|---|---|---|---|---|
| sweep4 | 64 | 8 | 13.78 | 26.44 | 7.12 | 1.45 | 1.13 | - | - | - |
| sweep4 | 64 | 16 | 5.76 | 10.00 | 2.29 | 1.50 | 1.16 | - | - | - |
| sweep4 | 64 | 32 | 4.95 | 7.75 | 0.53 | 2.36 | 1.51 | - | - | - |
| sweep5 | 16 | 32 | 11.65 | 22.11 | 0.0001 | 1.45 | 1.11 | - | - | - |
| sweep5 | 32 | 32 | 4.69 | 8.10 | 0.0001 | 1.51 | 1.15 | - | - | - |
| sweep5 | 64 | 32 | 5.00 | 7.56 | 0.60 | 2.37 | 1.44 | 19.2 | 142 | 1.2% |

**Conclusion:** CPU interference is now measurable. With N=64, K=32 the pool runs ~28-32 CPU-bound workers inside a 22-core quota: tool exec inflates 1.45 -> 2.36 s (+63%) and, more importantly, the LLM turn inflates 1.10 -> 1.44-1.51 s (+35%) although the GPU is never idle (engine idle 1.2%), i.e. the vLLM front end is being starved of CPU. Both N=32 (tuned global cap) and K=16 remove the inflation but add queueing; at this rate the tuned global cap (p50 4.69) beats K=16 (p50 5.76) and ties K=32 (4.95-5.00). Intermediate K (20-24) and the joint N x K grid are untested; that is grid1. Note the executor pool was capped at k_max=32, so "K=32" was not an unlimited tool stage (queue 0.5-0.6 s); grid1 raises k_max to 64.

## 2026-10-17 — Operational notes from the grid1 launch (pro6000)

- Killing the executor parent left its 32 forked pool workers orphaned; they had inherited the listening socket, so port 8100 stayed "in use" and connections hung in the backlog (symptom: curl and runs hang, new executor fails to bind). Fix: pool uses `multiprocessing.get_context("spawn")` so workers never inherit the socket; `experiments/restart_executor.sh` waits for all executor processes to exit.
- `pkill -f`/`pgrep -f` patterns placed directly in an ssh command line match that ssh session's own shell and kill it. All process management now lives in script files (`kill_runs.sh`, `restart_executor.sh`, `launch_grid.sh`); ssh command lines never contain the patterns.
- A first grid1 attempt ran two drivers concurrently for a few minutes (a stalled launch revived when the port freed). Its output was deleted; grid1 was relaunched from scratch with `bash experiments/launch_grid.sh analysis large 20 200 grid1_large_r20 "32 48 64" "16 20 24 32 64"`.

## 2026-10-17 — grid1: N x K grid, analysis/large, 20 req/s, 200 requests per cell (pro6000)

**Why:** the central midterm question: once N is tuned, does a tool-stage K still buy anything, and where does the gain come from?

**Changes:** executor restarted with `--k 64 --k-max 64` (K=64 is an unlimited tool stage at this load); spawn-based pool; run-time sampler on; `experiments/grid.sh`, `launch_grid.sh`.

**Commands:** `bash experiments/launch_grid.sh analysis large 20 200 grid1_large_r20 "32 48 64" "16 20 24 32 64"` (seed 0, 10 tasks cycled). Figures: figures/grid1_large_r20/grid.png and timeline_*.png; raw data mirrored to runs/grid1_large_r20/.

**Result:** 200/200 correct, 0 errors in all 15 cells. Mean seconds per request by stage (admit = waiting for the global cap N; tool_q = waiting for a tool worker; other = unaccounted, 0.01-0.03 s everywhere):

| N | K | p50 | p95 | admit | LLM | tool_q | tool exec | CPU cores | throttled |
|---|---|---|---|---|---|---|---|---|---|
| 32 | 16 | 5.61 | 10.07 | 3.05 | 1.15 | 0.31 | 1.51 | 15.1 | 0 |
| 32 | 20 | 4.79 | 8.19 | 2.35 | 1.15 | 0.00 | 1.51 | 16.5 | 0 |
| 32 | 24 | 4.65 | 8.04 | 2.28 | 1.16 | 0.00 | 1.49 | 16.3 | 1 |
| 32 | 32 | 4.77 | 8.06 | 2.33 | 1.16 | 0.00 | 1.50 | 16.3 | 5 |
| 32 | 64 | 4.64 | 7.94 | 2.26 | 1.16 | 0.00 | 1.48 | 16.2 | 5 |
| 48 | 16 | 5.62 | 9.95 | 1.83 | 1.16 | 1.44 | 1.50 | 15.2 | 0 |
| 48 | 20 | 4.14 | 6.51 | 0.91 | 1.18 | 0.67 | 1.49 | 18.2 | 0 |
| 48 | 24 | 4.17 | 6.55 | 0.99 | 1.22 | 0.41 | 1.74 | 19.1 | 128 |
| 48 | 32 | 4.71 | 7.12 | 1.33 | 1.39 | 0.01 | 2.13 | 18.9 | 135 |
| 48 | 64 | 4.59 | 6.88 | 1.24 | 1.39 | 0.00 | 2.07 | 18.9 | 131 |
| 64 | 16 | 5.69 | 9.84 | 0.96 | 1.17 | 2.26 | 1.49 | 15.2 | 0 |
| 64 | 20 | 4.02 | 6.54 | 0.34 | 1.20 | 1.21 | 1.50 | 17.9 | 1 |
| 64 | 24 | 4.34 | 6.83 | 0.43 | 1.24 | 1.03 | 1.77 | 18.9 | 132 |
| 64 | 32 | 4.84 | 7.34 | 0.68 | 1.55 | 0.45 | 2.31 | 19.2 | 134 |
| 64 | 64 | 5.44 | 7.93 | 0.92 | 1.71 | 0.00 | 2.77 | 19.2 | 142 |

**Conclusion (single seed; repeats pending):**
- No limit at all (N=64, K=64): CPU over-subscription inflates tool exec to 2.77 s and the LLM turn to 1.71 s; p50 5.44, p95 7.93.
- Best N-only (N=32, any K>=24): removes the inflation (LLM 1.16, exec 1.48) but requests wait 2.3 s at admission, including requests that only needed the GPU; p50 4.64, p95 7.94.
- Best K-only (N=64, K=20): same uninflated service times, 1.2 s tool-queue wait but only 0.34 s admission wait; p50 4.02, p95 6.54. Joint N=48,K=20 is equivalent (4.14 / 6.51).
- So at this operating point a tool-stage limit beats the tuned global cap by ~13% p50 and ~18% p95, and the decomposition shows why: K throttles only the CPU phase, N throttles the GPU phase too. The useful K is ~20 on a 22-core quota (K>=24 triggers quota throttling: 128+ periods and exec +17-87%).
- This is the heavy family only (phi ~56%); the light family and the medium fixture are untested under load, and run-to-run noise is unknown until the seed repeats finish.

## 2026-10-17 — grid1 repeats with seeds 1 and 2 (key cells), analysis/large, 20 req/s (pro6000)

**Why:** grid1 was a single seed; check that the N-only vs K ordering survives different Poisson arrival sequences.

**Changes:** `experiments/grid.sh` takes `SEED` (passed to `--seed`, which sets both the arrival sequence and the task sample).

**Commands:**
```
SEED=1 bash experiments/grid.sh analysis large 20 200 grid1_rep_s1 "32 48 64" "20 64"
SEED=2 bash experiments/grid.sh analysis large 20 200 grid1_rep_s2 "32 48 64" "20 64"
```

**Result:** 200/200 correct, 0 errors in all 12 runs. Seed 1 is uniformly slower (burstier arrival sequence), so compare within a seed. Per-seed p50 / p95:

| N | K | seed 0 | seed 1 | seed 2 | mean p50 | mean p95 |
|---|---|---|---|---|---|---|
| 32 | 64 (N-only) | 4.64 / 7.94 | 5.73 / 9.31 | 4.55 / 7.88 | 4.97 | 8.37 |
| 48 | 64 (N-only) | 4.59 / 6.88 | 5.24 / 8.30 | 4.78 / 7.53 | 4.87 | 7.57 |
| 64 | 64 (no limit) | 5.44 / 7.93 | 6.46 / 9.18 | 5.40 / 8.59 | 5.77 | 8.57 |
| 32 | 20 | 4.79 / 8.19 | 5.52 / 9.22 | 4.67 / 7.90 | 4.99 | 8.44 |
| 48 | 20 | 4.14 / 6.51 | 4.76 / 7.68 | 4.17 / 6.86 | 4.36 | 7.01 |
| 64 | 20 | 4.02 / 6.54 | 4.94 / 7.66 | 4.19 / 6.93 | 4.38 | 7.04 |

Stage means are stable across seeds: with K=20 tool exec stays 1.47-1.51 s and LLM 1.10-1.24 s at every N; with K=64 and N>=48 exec is 2.07-2.84 s and LLM 1.36-1.85 s with 131-148 throttled periods.

**Conclusion:** the ordering holds in all three seeds: the best N-only configuration (N=32 or 48, p50 4.87-4.97, p95 7.57-8.37) is beaten by N>=48 with K=20 (p50 4.36-4.38, p95 7.01-7.04), about 11% on p50 and 7-16% on p95, and the gap is larger than the within-cell spread between seeds 0 and 2 (<0.3 s) though comparable to the seed-1 offset, so paired-by-seed comparison is the right statistic. With only 3 seeds and 200 requests per run this is evidence, not a confidence interval; the full pilot needs 3+ runs per cell at 500 completions.

## 2026-10-17 — grid2: light-family control (lookup, TPC-H SQLite), 20 req/s (pro6000)

**Why:** the proposal's inference-dominated control: with phi < 1%, neither knob should matter and any K effect would be controller overhead.

**Changes:** none.

**Commands:** `bash experiments/launch_grid.sh lookup - 20 200 grid2_lookup_r20 "32 64" "4 16 64"` (seed 0). Figures: figures/grid2_lookup_r20/.

**Result:** 200/200 correct, 0 errors in all 6 cells.

| N | K | p50 s | p95 s | admit | LLM s | tool queue | tool exec | phi | CPU cores | max running |
|---|---|---|---|---|---|---|---|---|---|---|
| 32 | 4 | 0.647 | 0.701 | 0 | 0.62 | 0.0001 | 0.004 | 0.6% | 1.1 | 18 |
| 32 | 16 | 0.646 | 0.716 | 0 | 0.63 | 0.0001 | 0.004 | 0.7% | 1.3 | 16 |
| 32 | 64 | 0.646 | 0.687 | 0 | 0.62 | 0.0001 | 0.003 | 0.5% | 1.0 | 18 |
| 64 | 4 | 0.656 | 0.712 | 0 | 0.63 | 0.0001 | 0.004 | 0.6% | 1.2 | 18 |
| 64 | 16 | 0.642 | 0.703 | 0 | 0.62 | 0.0001 | 0.003 | 0.5% | 1.0 | 18 |
| 64 | 64 | 0.648 | 0.705 | 0 | 0.62 | 0.0001 | 0.003 | 0.5% | 1.1 | 18 |

**Conclusion:** at the same 20 req/s where the heavy family shows an 11% gain from K, the light family is flat within 0.01 s across all six cells (p50 0.64-0.66 s, equal to the unloaded 0.61 s). Tool CPU is ~1 core and neither cap ever binds (at most 18 requests in the engine against N=32). The tool executor adds no measurable overhead in the low-phi regime. Note the GPU is far from saturated here (p50 unchanged from unloaded); the GPU-bound side of the light family would need a much higher rate.
