# Project plan (written 2026-10-17, revised the same day after review; 3 days before the midterm)

Current hardware findings and the next protocol are maintained in
[EXPERIMENT_LOG.md](EXPERIMENT_LOG.md). The plan below is historical.

Research notes behind this plan: `docs/research/01_papers_agent_serving.md`,
`02_classic_systems_prior_art.md`, `03_reusable_infra.md`.

## 1. Where the proposal stands after the survey

**Verdict: BUILD, with the main claim narrowed.** The mechanism (cap concurrent CPU tool
executions, queue the rest) is not novel: Choi et al. (arXiv 2609.19947, Sep 2026) implemented
it and found it helps a CPU-bound RAQA agent (3.23x) but hurts SWE-bench (2.76x slower). Raj et
al. (arXiv 2511.00739 v3) tune a single request-level cap: the baseline N=256 is the knee of the
GPU throughput-vs-batch curve, and they sweep Ncap over 48/64/82/96 before picking 64 as the
queueing-vs-service-time balance. So "request-level concurrency tuning to fix CPU/GPU
coordination" is already studied. The proposal said "we do not claim CPU-aware agent scheduling
as a novel problem", so this is a sharpening, not a retreat.

Main claim going forward: **once the global request limit N is already tuned, when does a
separate tool-stage limit K still buy anything, and where does the gain come from?** This is
narrower than "find phi*" and supports a useful negative result.

What remains open:
1. N and K as two independent knobs in a co-located vLLM + CPU-tool deployment, with N tuned
   first. Choi et al. used a remote API (no GPU, so the GPU-idleness cost of tool queueing was
   invisible). Raj et al. tune one request-level knob and never add a second, tool-stage one.
2. Whether the tool-time fraction phi predicts the benefit boundary (H2). Choi et al.'s 62% /
   39% / 10.5% are averages over different task families with different tools, resource
   demands and concurrency behavior, not a controlled phi sweep, so they do not bracket a
   threshold. Nobody has swept phi while holding the rest fixed. phi stays a descriptive
   variable; the primary result is a benefit-region map over arrival rate x fixture size, with
   CPU demand and tool service-time inflation recorded at every point. A conditional phi* is
   estimated only if that map shows a stable boundary. "phi does not predict the benefit" is
   itself a valid finding.
3. Adaptive K under a non-stationary mix (H3). All prior caps are static.
4. Our regime (LangGraph + vLLM + SQLite/pandas data analysis) is low-to-mid phi and unmeasured;
   the IISWC'26 Claude Code study reports DABStep (data analysis) at only 2-4% tool time, so the
   null result is a live possibility and must be reported as such.

Caveat on the proposal's Amdahl argument: "tool time is 1% so the gain is at most 1%" only
holds if the other stages are unchanged. If K also reduces CPU interference with the vLLM
front end, the LLM stage time itself changes, so the serial bound does not cap the gain. The
CPU-isolation ablation below exists to tell these two sources apart.

Related-work additions a reviewer will expect: SEDA (SOSP'01) + Welsh&Culler USITS'03 (per-stage
pools and controllers), Breakwater (OSDI'20), DAGOR (SoCC'18), Netflix/Envoy adaptive concurrency
limiters, Open-vs-Closed (NSDI'06) + coordinated omission, TraceLab and Aries as released agent
trace artifacts. Chung et al. IISWC'26 (CPU starvation inflates TTFT 1.47-7.11x) is a
multi-GPU study and is cited as motivation only, not as a mechanism verified for our single-GPU
box.

Reusable artifacts: none provide an agent-level open-loop load generator with a real tool
executor, so the harness itself is a contribution. Reusable pieces: InfiAgent-DABench tasks,
TPC-H SQLite fixtures, vLLM OTel spans, OpenInference LangChain instrumentation, Aries/TraceLab
traces for calibrating tool-time distributions.

## 2. Midterm deliverable (presentation 2026-10-20, report 2026-10-22)

Honest status for the slides: the Sep 27 pilot did not happen; the midterm shows the harness
working end to end and a first coarse N x K comparison, not a resolved H1.

Must-have, in build order:
1. `executor/`: FastAPI tool-executor service. FIFO admission via `anyio.CapacityLimiter(K)`,
   `ProcessPoolExecutor` workers with capped native threads, per-call `t_enqueue`, `t_start`,
   `t_end` returned in the response. K is set at startup; a resize endpoint is one line and may
   be added, but nothing at the midterm depends on it.
2. `workloads/`: one light task family (TPC-H SF0.01 SQLite lookups) and one candidate heavy
   family (DABench-style pandas tasks on a scaled-up CSV), 5-10 tasks each with reference
   answers. The full 10+20 task sets come later.
3. `agent/`: LangGraph ReAct agent (`langchain.agents.create_agent`), tools are thin httpx calls
   to the executor, `enable_thinking=false`, parallel tool calls disabled, request_id in config.
   Per-LLM-call wall time recorded in the agent process from the OpenAI client.
4. `loadgen/`: asyncio open-loop Poisson generator, fixed task order, per-request arrival /
   finish timestamps, counts unfinished requests at run end, global in-flight cap N enforced
   here with a semaphore.
5. `experiments/`: one sweep script over (rate, N, K); writes `requests.csv` (one row per
   request: arrival, finish, LLM time, tool queue time, tool exec time, correct?) and a
   manifest; `analysis/` makes two figures: a per-request stage timeline and p50/p95 latency
   plus goodput vs K at the tuned N.

Deferred past the midterm: full task sets, OTel + Phoenix + vLLM span join (own timestamps are
enough for stage timing now), the dynamic-K interface, py-spy and cgroup accounting.

Demo for the talk: one request's stage timeline, the coarse N x K grid at one or two arrival
rates on the heavy fixture, and the measured phi for both families placed against the prior-work
distribution (Raj, Choi, TraceLab, IISWC).

### Status at the end of 2026-10-17

Items 1-5 of the must-have list are built and tested (26 unit tests, `README.md` has the reproduction
steps); the executor also exposes a resize endpoint and the run command records vLLM gauges and cgroup
CPU usage. Live results so far (all on the rented RTX PRO 6000 box, Qwen3-8B, analysis/large unless
noted; details and tables in `docs/EXPERIMENT_LOG.md`):

- Unloaded tool-time share: lookup 0.9%, analysis/small 3%, analysis/large 62%.
- 4 req/s: K below 8 only adds queueing; K >= 8 is flat at the unloaded latency; no interference.
- 10 req/s: tuned N alone and large N with K >= 16 are indistinguishable (p50 2.43-2.46 s).
- 20 req/s (CPU demand above the 22-core quota): with no limit, tool exec inflates 1.45 -> 2.8 s and the
  LLM turn 1.10 -> 1.7 s with the GPU never idle. Best N-only (N=32-48) gives p50 4.87-4.97 / p95
  7.57-8.37 s; N >= 48 with K=20 gives 4.36-4.38 / 7.01-7.04 s, in all three seeds. The decomposition
  shows why: N makes requests wait at admission including their GPU-only work; K=20 only delays the
  tool phase and keeps the CPU below the quota (K >= 24 throttles).

So on the heavy family at this one operating point, the answer to the narrowed main claim is yes, K
has an independent benefit after N is tuned, of roughly 11% on p50 and 7-16% on p95. Open before this
can be stated generally: light-family control under load (running), medium fixture, confidence
intervals, the CPU-isolation ablation, and whether the result survives on dedicated cores rather than
a cgroup quota.

## 3. Roadmap after the midterm

- Oct 23 - Nov 1 (pilot): rate x N sweep first to find the tuned N per family; then rate x K at
  that N; 3 runs, 500 completions where p95 matters; record CPU demand and tool service-time
  inflation vs concurrency. Decision: K has independent value after N is tuned, or not. If not,
  switch to the characterization branch.
- Nov 2 - Nov 15: held-out evaluation of tuned N vs tuned (N, K); benefit-region map over rate x
  fixture; CPU-isolation ablation (below) on the configurations where K shows a benefit.
- Nov 16 - Nov 22 (only if distinct mixes have distinct optimal K): adaptive K. The controller
  is chosen after the static response is measured, not now. Pre-admission queue wait alone
  cannot be the signal: with ample cores it rises as K shrinks, so it does not identify the
  direction of adjustment. Candidate signals are tool service-time inflation relative to the
  unloaded value, CPU headroom, and queue occupancy together, as the proposal states. Evaluate
  on Raj et al.'s ON/OFF mix-switch protocol.
- Nov 23 - Dec 8: reproduction, artifact, final talk.

CPU-isolation ablation: hold the total CPU budget fixed and compare (a) vLLM and tool workers
sharing all cores with (b) vLLM pinned to a reserved cpuset and tool workers on the rest. Run
baseline and K under both. If K's gain disappears under (b), the gain was interference
protection that static partitioning already provides; if it survives, K is doing something
partitioning cannot. Engine-idle fraction (`num_requests_running == 0`) alone cannot make this
attribution.

## 4. Hardware

Local box (WSL2, RTX 4070 Laptop 8 GB, 32 threads, 15 GB RAM): CPU-only dev and replay only;
vLLM on WSL2 is possible but slow to install and cannot hold Qwen3-8B.

Rented box for live runs (AutoDL). The CPU core count is the contended resource, so it matters
more than usual:
- GPU: one 48 GB card (L20 / A40 / A6000) is the sweet spot. Qwen3-8B bf16 weights are 16.4 GB
  and KV cache is about 144 KB/token, so a 24 GB 4090 leaves ~4 GB KV, roughly 3-4 concurrent
  agents at 8k context, too few to load the GPU. 48 GB gives ~26 GB KV, roughly 20-40 concurrent
  agents. An 80 GB A800 also works. Fallback on 24 GB: Qwen/Qwen3-8B-FP8 (8.7 GB weights).
- CPU: at least 16 vCPU, prefer 20+, and record whether they are shared. Memory 64 GB+.
- Disk: 100 GB data disk (model 16 GB, HF cache, traces).
- Image: Ubuntu 22.04, CUDA 12.4+ base; we install vLLM with uv.
