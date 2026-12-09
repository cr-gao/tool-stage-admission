# Experiment log and conclusions

This is the single maintained hardware-investigation record. Reproduction commands
are in the root README. New code belongs on main; raw data, environment records,
figures and summaries belong on results. The December results links below target
that branch are separate from code history. The earlier reproduction/mixed
results were published as `177812d`; CPU round 1 adds compact derived evidence,
not the full remote JSONL archive. Code remains on `research/hardware-contention`.

## 2026-12-08 - Long-run controlled workflow confirmation

**Decision:** the preregistered confirmation gate passed. The six profiled
high-load pairs all favor K=20, the median p95 gain is 16.9%, completion rate
improves, every tool-output check passes, and the unprofiled pair agrees. This
supports a controlled overload result, not steady-state latency or autonomous
agent accuracy. Earlier small-data agent pilots were discarded from project
results; their failure/debug traces are not part of this publication.

### Workload and protocol

Pinned DABstep payments data (revision
`50d94eb1ae2e7ee5fe15fd58f417b5d996cec48d`, CC BY 4.0) supplies four projected
columns. Repeating the 138,236 public rows 16 times gives 2,211,776 rows.
This is a synthetic volume study over public data, not additional independent
transactions or official DABstep tasks. Session stages are CSV parse/sort/groupby,
then CSV parse/aggregate/join, each followed by a real Qwen3-8B interpretation.
The fixed Python workflow removes generated-code failures. Row count, group
count and join-count checksum are checked; the computed mean-amount intermediate,
sort ordering and LLM prose are not independently graded. Inputs are read-only
hardlinks sharing page cache; Python state and DataFrames remain per session.

The short size calibration chose the first scale meeting >=1 tool CPU-second
per session and memory-safe N>=32, not a scale chosen by cap benefit. Selected
isolated CPU demand was 1.296 seconds/session; peak worker RSS about 580 MiB.
The initial 19-stage pilot indicated a cap benefit at 16 sessions/s. Confirmation
froze data, model, N=48 and K=20 versus nonbinding K=48. One native/parser thread
is configured per worker; worker startup and inference support remain outside K.

Confirmation `heavy_workflow_20261208_070559` completed 21 stages:
96-session warmup; six paired seeds (10-15) at 16 sessions/s and 4,800 sessions/run;
three paired seeds (16-18) at 10.1863 sessions/s and 3,000 sessions/run; one
unprofiled pair (seed 19), 4,800 sessions/run. K order is alternated across seeds.
All 85,296 sessions passed the tool-output invariants, with no session/tool errors.
There are 85,200 measured sessions, excluding warmup. Use the run pair, not each
request, as the unit of replication.

### Results and uncertainty

Means across the six high-load runs per K:

| Metric | K=48 | K=20 |
|---|---:|---:|
| Scheduled-arrival p50 | 155.08 s | 127.52 s |
| Scheduled-arrival p95 | 290.06 s | 240.12 s |
| Batch completion rate (not SLO goodput) | 7.954/s | 8.701/s |
| Mean N wait/session | 147.96 s | 122.17 s |
| Mean K wait/session | ~0 s | 1.374 s |
| Tool wall time/session | 3.457 s | 2.268 s |
| Tool CPU time/session | 1.914 s | 1.736 s |
| LLM call time/session | 1.098 s | 0.859 s |
| Cgroup CPU equivalents | 21.823 | 21.888 |
| Throttled quota periods | 98.71% | 98.75% |
| CPU PSI some (counter delta / sampled span) | 42.73% | 22.72% |

Paired high-load p95 reductions: 16.45%, 13.53%, 21.40%, 16.14%, 17.35%, 18.34%.
Median 16.90%; exploratory run-pair bootstrap 95% interval 14.83-19.87%.
The two-sided sign-flip sensitivity calculation gives p=0.03125, assuming
exchangeability of the six paired effects. These are sequential runs on one
machine; temporal correlation and only six pairs limit inferential strength.
The fixed 30-270 s scheduled-arrival window also favors K=20 in all six pairs.
The unprofiled pair has 18.52% lower p95 and 10.62% higher completion rate.
It confirms direction without sampling, not an independent measurement of
profiler overhead. The lower-load pairs also favor K=20 (p95 gains 29.76-40.66%).

**Both offered rates overload this end-to-end implementation.** Arrival streams
last about five minutes but completion takes roughly 9-10 minutes at the high
rate. Growing N queues dominate latency. Fitted N-wait growth versus scheduled
arrival time is about 1.007 versus 0.826 seconds/second at K48/K20. These are
finite-batch queue-growth measures, not stationary queueing parameters. The
lower-rate condition is a lower-load comparison, not an unsaturated control.
The pilot's short latency curves did not reveal this sustained accumulation.

### What explains the benefit, and what does not

Under sustained overload both caps fully consume the CPU budget and throttle in
almost every quota period. Therefore, fewer throttled periods is NOT the long-run
explanation. K20 completes more work with essentially the same aggregate CPU
consumption, lower tool CPU cost, lower CPU PSI and shorter execution wall time.
Involuntary context switches average 40.57 versus 26.93 per session (K48/K20).
This supports less execution-phase competition and better useful CPU efficiency;
explicit K waiting is offset by faster processing and slower upstream queue growth.
Tool wall-minus-CPU is not a pure scheduler-wait measurement.

Memory PSI is zero and tool major faults are zero; sampled container memory peaks
are about 61-64 GiB, below the 110 GiB limit. This does not exclude cache/bandwidth
competition. No PMU cache-miss/IPC/DRAM-bandwidth attribution is possible here.
LLM completion tokens average 61/session in both conditions, but its latency
change is not proof that GPU kernels accelerate: support CPU and changed arrival/
batching patterns remain confounded. N was fixed, not retuned for this workload;
we do not claim superiority to all N-only configurations. Worker imports/startup
and tokenization overhead are included in system performance and outside tool K.

### Evidence and next characterization

Results branch: `runs/heavy_confirmation_20261208/` contains original per-run
summaries, compressed per-session scalar records, ~1 Hz cgroup samples with both
endpoints preserved, frozen protocol, source hashes, environment/model provenance,
and derived analysis. Full high-rate process traces, prompts and tool responses
remain remote. Exported memory peaks are sampling lower bounds. Code and results
are committed to separate branches. Regenerate with
`python -m experiments.analyze_heavy_confirmation <results-directory> --figures <figure-directory>`.

Next work should distinguish operation-specific CPU cost from scheduling wait:
phase-level parsing/sort/groupby/join timing and schedstat deltas; CPU-placement
controls for tools versus inference support; reload/preload controls. CPU affinity
alone does not divide a shared cgroup quota. Keep negative controls and do not
interpret these runs as direct cache or DRAM counter evidence.

## CPU characterization round 1: completed

All 130 jobs completed in 2 h 16 min: three smoke jobs, one ten-window
profiler pilot, and 126 measured conditions. All 3,087,326 measured calls
matched numerical references. No LLM server ran during this round. These
are closed-loop, saturated tool microbenchmarks on synthetic fixtures, not
agent request latencies or newly collected production workloads.

The 200 ms process sampler passed its five-pair legacy CSV/K20 pilot:
median p95 overhead 1.27%, cgroup CPU/operation increase 1.60%, and throughput
loss 0.83%, below the declared 3% gate. This gate covers that condition only.

### Concurrency and quota

Means over five repetitions, one configured native thread:

| Tool | K20 throughput (ops/s) | K32 throughput (ops/s) | Change |
|---|---:|---:|---:|
| pandas 2.3.3 CSV + groupby | 12.790 | 11.647 | -8.9% |
| Preloaded dataframe groupby | 98.074 | 94.187 | -4.0% |
| SQLite scan + sum | 2684.451 | 2089.524 | -22.2% |

CSV worker wall/CPU time rises from 1.546/1.545 s at K20 to 2.711/1.843 s
at K32. Thus both off-CPU delay and CPU cost per operation increase. K32
consumes about 21.8 CPU-equivalents and incurs roughly 607 throttled periods
per run, whereas K20 has none. CPU PSI some rises to 31.0% and the observed
worker schedstat wait/(runtime+wait) ratio is about 32%. The latter is a
sampled scheduler-accounting ratio, not an exact decomposition of request
latency or a separate measurement of quota-wait time.

Preloading removes CSV parsing and repeated file reads but does not remove
the K32 throughput decline. This weakens a disk-only explanation. It does
not isolate cache versus DRAM, since preloading also changes allocations
and working sets. Increased CPU time per operation leaves room for cache,
memory, frequency, kernel overhead and other effects; counters are needed
to distinguish them.

### Native-thread oversubscription

Means over three repetitions of pandas 3.1.2 CSV + groupby:

| K | Throughput, 1 parser thread | Throughput, 6 parser threads | Throttled periods, 1 vs 6 threads |
|---|---:|---:|---:|
| 8 | 11.903 ops/s | 21.858 ops/s | 0% vs 42.5% |
| 20 | 26.935 ops/s | 17.729 ops/s | 0% vs 99.3% |
| 32 | 22.940 ops/s | 13.706 ops/s | 99.2% vs 99.7% |

Per-call parallelism helps at low process concurrency and hurts aggregate
throughput at higher concurrency. Therefore K alone does not describe CPU
pressure: native thread parallelism and phase overlap matter as well.
Legacy workers each have three live threads but approximately one advancing
CPU-time thread; live thread count alone overstates their parallel demand.
Short-lived parser threads can start and exit between snapshots, so observed
active-thread counts are incomplete and cannot be read as simultaneous cores.

### Memory and measurement limits

Measured cgroup memory PSI, reclaim scans and memory-limit/OOM events are
zero throughout. Worker storage read_bytes deltas are zero after warmup;
major faults are absent or rare. Sampled peak aggregate worker PSS reaches
about 12.5 GiB in the largest modern setting, below the 110 GiB container
limit. These observations argue against capacity/reclaim or storage reads
as the dominant explanation for this warmed workload. They do not rule out
DRAM-bandwidth or CPU-cache contention; neither was measured directly.

**Profiler limitation discovered after the pilot:** procfs scans average
2.1-2.7 s at modern K32/T4-T6, with a maximum near 4 s, despite a requested
200 ms interval. Samples are sequential and non-atomic. The nominal period
therefore does not describe actual resolution, and profiler overhead is
unvalidated in these conditions. SQL's short calls may also incur significant
pool/client overhead. Treat these results as mechanism evidence requiring
a targeted sampler-off confirmation, not an unbiased final performance curve.

Next: repeat K20/K32 and modern T1/T6 with instrumentation disabled and with
a cheaper sampler, counterbalanced across five pairs. Move PSS/NUMA scans out
of the high-rate path and explicitly record thread lifetime/coverage. Validate
that the throughput reversal persists before the large agent sweep or claims
about exact thread-wait shares. Then proceed to fixed inference/tool replay.

Local summaries and figures: `runs/cpu_characterization_round1/analysis/`
(`per_run.csv`, `group_means.csv`, `legacy_scaling.png`, `native_threads.png`).
Metadata, per-run manifests and derived timelines are downloaded. Approximately
14 GiB of original JSONL traces remain on AutoDL at
`/root/autodl-tmp/hardware-investigation/runs/cpu_characterization_round1/`;
the summary download is not a full raw-data backup. Compact evidence is published
separately on the results branch under `runs/cpu_characterization_round1/` and
`figures/cpu_characterization_round1/`.

## Next protocol: characterize resources before expanding the policy sweep

Status: the profiling pilot and first tool-only characterization above are
complete. The larger mixed-agent sweep, fixed replay and real-application
adapters below remain planned. The measurements establish a quota-sensitive
regime, not cache or memory-bandwidth attribution.

### What to measure and how to distinguish causes

| Question | Measurements | Controlled comparison and interpretation |
|---|---|---|
| Are threads runnable but unable to execute? | Per-process/thread CPU time, state, context switches, `/proc/PID/task/TID/schedstat` runtime and run-queue delay when available; cgroup quota and CPU PSI | Separate executor workers, vLLM engine/frontend and load generator by PID/TID. Correlate delays with tool spans and throttled periods. Wall minus process CPU is not itself a scheduler-wait measurement, especially for multithreaded tools. |
| Are native thread pools oversubscribed? | Actual live/active thread counts, per-thread CPU time, library/version/thread configuration | Sweep tool-native threads 1/2/4/6 separately from process concurrency K. OMP/BLAS limits do not control pandas 3.1 parser threads. A count of sleeping threads does not demonstrate CPU contention. |
| Is memory capacity/reclaim responsible? | RSS, lower-frequency PSS, cgroup anon/file memory, page faults, memory PSI, reclaim/refault and OOM events | Compare persistent versus per-call dataframes with a fixed memory budget. Account for shared pages; summed RSS overcounts them. Page faults are not CPU-cache misses. |
| Is it storage or file-cache behavior? | Per-process I/O, cgroup io.stat/io.pressure, major faults, read/parse phase duration | Warm-file reads versus separately prepared cold-file conditions and preloaded frames. Preloading removes parsing/allocation too, so it is not a pure disk intervention. Do not drop host caches on a shared rental. |
| Is it CPU cache or DRAM bandwidth? | With permissions: cycles, instructions, IPC, model-specific LLC events/MPKI, memory-stall events; socket memory-controller read/write bandwidth | Compare working sets below/above measured LLC size and streaming versus compute kernels, then real tools. Control instructions/work, placement, frequency and quota. LLC misses alone do not prove bandwidth saturation; compare bandwidth with a measured local sustainable baseline. |
| Is NUMA/SMT placement involved? | CPU/socket/core/SMT topology, worker affinity, numa_maps, permitted NUMA counters | Compare one NUMA node, distributed placement, and disjoint physical-core sets at fixed total allocation. Affinity is not isolation from a shared parent quota. Uncore traffic may include other tenants. |

On the present container, perf_event_open is denied and scheduler tracepoints
are unavailable. Probe procfs scheduler statistics before relying on them;
zeros may mean accounting is disabled. CPU/memory/I/O PSI and procfs accounting
can support a scheduling/reclaim investigation, but cannot replace LLC or IMC
counters. For definitive cache/bandwidth claims, use a dedicated host with
PMU/uncore access (possibly a separate CPU-only host for tool characterization),
then validate end-to-end findings on the GPU deployment. Do not present the
CPU-only machine as a reproduction of the co-located GPU mechanism.

References for measurement semantics: [Linux scheduler statistics](https://www.kernel.org/doc/html/latest/scheduler/sched-stats.html),
[PSI](https://www.kernel.org/doc/html/latest/accounting/psi.html), and
[Intel PCM](https://github.com/intel/pcm). PCM access and supported events must
be checked on the actual host; no privileged collection has been performed.

### Papers and implications for workload selection

| Source | Relevant observation | Implication for our experiment |
|---|---|---|
| [Choi et al., Not All AI Agents Are Equal, sections IV-C and V-A](https://arxiv.org/html/2609.19947v1) | Concurrent tools expose CPU, disk and memory bottlenecks depending on task. Their CPU admission policy helps retrieval QA but hurts SWE-bench in the tested setting. LLMs are remote APIs. | Include retrieval, coding and a remote-wait control; do not assume every tool benefits from a cap or transfer their speedups to co-located inference. |
| [AgentCgroup v3, section 3](https://arxiv.org/html/2602.09345v3) | Coding-agent measurements show tool-driven memory bursts and memory-limited concurrency despite low average CPU demand. | Record persistent state plus peak memory and retain burst/idle intervals. Do not model a coding agent as a continuous CPU spinner. |
| [AgentSysBench v1, sections 3 and 5](https://arxiv.org/html/2608.15127v1) | Its applications combine components with different resource affinities and exhibit task/invocation-dependent behavior. | Select a few distinct tool families and measure each locally before assembling a mixture; do not label every slowdown CPU contention. |
| [TraceLab](https://arxiv.org/abs/2606.30560) | Coding-agent traces expose long loops and diverse, heavy-tailed tool durations. | Preserve session structure, fan-out and temporal clustering when trace fields permit. A duration trace is not a CPU, cache or memory-demand trace. |
| [DABstep paper](https://arxiv.org/abs/2506.23719) and [dataset introduction](https://huggingface.co/blog/dabstep) | Realistic multi-step data-analysis tasks require understanding and cross-referencing data/documents. This is a task benchmark, not a hardware profile. | Start with a stratified subset and replay actual validated parsing/filtering/join/aggregation calls. Keep task answers as correctness gates. |

Use DABstep-style analysis as the first extension closest to our current code:
20-30 selected tasks spanning small/large data, joins, aggregation and text
processing, selected without regard to whether K helps. Pin dataset revisions,
library versions, generated programs and expected results. Measure original
input sizes first. Any scaled copies must be labeled synthetic sensitivity tests.
Retain pandas 2.3.3 as the historical control; use a separately pinned modern
stack for application relevance rather than choosing an older parser to force load.

Add local retrieval (fixed corpus/index, BM25 or CPU vector search with a fixed
embedding input) and a small set of pinned repository search/test/build commands.
Run recorded commands in per-task workspaces with timeouts and output checks.
For coding, keep child processes and native threading in the accounting. Add
remote-wait calls as a negative control; deterministic local emulation is useful
for repeatability but must not be called a real network trace.

Do not invent a universal production mix such as 50/30/20. Report each family
alone first, then explicit sensitivity mixtures and trace-derived proportions
only when a suitable trace supplies them. Separate tool-trace replay from a
smaller real-agent validation so model accuracy does not obscure hardware effects.

### Bounded larger rounds

1. **Instrumentation pilot:** collect procfs/PSI plus worker phase timing at
   100-200 ms, retain quota samples at 20 ms, and sample PSS more slowly. Map
   PID start times to roles to handle reuse. Compare sampler-on/off paired runs;
   require measured p95 and CPU overhead below a predeclared 3% target or reduce
   sampling/detail. Measure 100-200 ms traces first; use finer sampling only for
   a selected mechanism case. Check disabled/missing counters explicitly.
2. **Tool-only characterization:** three families, K=1/4/8/16/20/32, five paired
   repetitions, 60 seconds offered work plus a bounded drain: 90 conditions.
   Calibrate per-family arrival rate from isolated demand; record arrivals,
   completions, timeouts and queue slope rather than assuming steady state.
   Start with one native thread, then sweep 1/2/4/6 at selected K values.
   Instrument child CPU time separately: process_time excludes subprocess CPU.
3. **Larger existing mixed control:** N48, K20/K64, seeds 0-4; rate 10/15/20;
   shuffled and 10/40/160-request clustered blocks; 3,200 measured requests and
   320 warmup per condition. This is 120 conditions and 384,000 measured
   requests. Nominal arrival time alone is about 8.5 hours; startup, warmup,
   drain and failures add time. Smoke-test each new configuration first.
   Counterbalance order and report per-seed effects, backlog growth and
   run-level uncertainty; do not claim stable p99 from 200 requests per class.
4. **Mechanism replay:** inference-only versus fixed inference plus independently
   scheduled tool traces, with identical prompts, token budgets and cache policy.
   Hold offered inference arrivals fixed; still record achieved batching, since
   service delays can change batches even with a fixed input schedule. Compare
   CPU-heavy, memory-streaming and real-tool disturbances. Synthetic kernels
   isolate mechanisms but are not application evidence.
5. **Real-agent validation:** run the selected analysis/retrieval/coding tasks
   end-to-end after tool characterization. Sweep N on training seeds, freeze it,
   and compare K on held-out seeds against the best N-only baseline. Report
   per-class correctness and latency; preserve negative results.

Run these as separate bounded rounds with a listener handoff, not one enormous
Cartesian-product job. No new remote jobs have been launched by this cleanup.
The mixed driver now exposes rate, N and block size while preserving round-1
defaults. The additional profiler/replay and application adapters are planned,
not implemented or validated yet.

### Commit separation

- **Main:** application timing/metric fixes and tests, pinned environment,
  parser/reproduction/mixed drivers, capability/resource collectors, analysis
  scripts, the listener, README instructions, and this one consolidated log.
- **Results:** prepared `runs/results_export_20261207/` contains `runs/`,
  `figures/` and a SHA256 manifest. Copy its contents into a results-branch
  checkout when publication is authorized. It contains 327 evidence/figure
  files before the manifest; raw original downloads remain locally intact.
  Setup logs/installers/transient PIDs are excluded. Capability records omit
  host identity fields and GPU UUID; that transformation is declared in the manifest.
- Intermediate hardware docs, provider setup/download scripts and obsolete
  wrappers were moved to ignored `.codex-notes/cleanup_20261207/`, not committed.
  Existing course reports and research notes are unchanged. Published links
  in this log become live only after the results payload is pushed.

Cleanup validation: 23 selected application/analysis/driver tests passed;
`git diff --check` passed. All 327 payload checksums were verified and known
session credential patterns were absent. Larger-round defaults preserve the
completed round-1 configuration; no fresh remote performance result is claimed.

## 2026-12-07 ? Mixed-workload round

December 7, 2026. Completed evidence, not a planned result.

### Baseline

The executor is pinned to pandas 2.3.3. The earlier reproduction established that
pandas 3.1.2 makes the same CSV tasks substantially faster, so the tool cap often
does not bind. Restoring pandas 2.3.3 restored the cap benefit on the replacement
machine. The exact historical pandas version is unknown; this is a controlled
reproduction of the effect, not a byte-identical historical environment.
See the reproduction section below.

One RTX PRO 6000 Blackwell serves Qwen3-8B through vLLM. CPU tools share a
22-CPU-equivalent cgroup quota with inference support and the harness; this is
not 22 dedicated cores. CPU PMU/scheduler tracing and GPU profiling remain
unavailable in the container.

### Round 1: same mixture, different ordering

Fixed N=48, K=64 versus 20, 20 Poisson arrivals/s, two seeds. Each condition
has 160 warmup and 400 measured requests. All 12 measured runs completed with
4,800/4,800 correct answers and zero errors. K=64 is effectively uncapped for
these serial-tool agents under N=48. Small/large CSVs contain 50,000/5,000,000 rows.

The positive control uses only large requests. Mixed cases use exactly 50/50
small and large tasks, either shuffled or in alternating blocks of 40 large,
40 small requests (roughly two seconds per block). Paired K runs have identical
task lists and scheduled arrival offsets. Shuffled and clustered cases have
the same task multiset within each seed. Seed 1 reverses condition and K order.

Values below are means of two per-run scheduled-arrival p95s, not pooled p95s.
Throttling columns list seed 0 / seed 1 counts over the whole measured run.

| Pattern | Class | p95 K64 (s) | p95 K20 (s) | Throttled periods K64 | K20 |
|---|---|---:|---:|---:|---:|
| All heavy | Large | 14.731 | 13.717 | 319 / 317 | 0 / 0 |
| 50/50 shuffled | Small | 2.180 | 2.168 | 9 / 15 | 0 / 0 |
| 50/50 shuffled | Large | 3.955 | 3.958 | 9 / 15 | 0 / 0 |
| 50/50 clustered | Small | 3.260 | 2.800 | 96 / 117 | 2 / 1 |
| 50/50 clustered | Large | 4.874 | 4.432 | 96 / 117 | 2 / 1 |

![Per-class latency, both seeds](https://github.com/cr-gao/tool-stage-admission/blob/results/figures/hardware_20261207/mixed_round1/class_p95.png)

Clustering matters even with the same average mix. K20 reduces clustered
small-request p95 by 7.9% and 18.4% in the two seeds; large-request reductions
are 5.8% and 11.7%. Shuffled results show no consistent material benefit.

In clustered runs, large-tool mean worker wall/CPU time changes from
2.067/1.677 s at K64 to 1.592/1.592 s at K20. Small tools take about 20 ms,
but small-request mean N wait falls from 0.681 to 0.374 s. Their added mean
K wait is about 0.154 s. Thus the observed improvement is consistent with
reducing heavy-work interference and global-admission backlog, rather than
making the small tool itself substantially faster.

![Observed concurrency and quota timeline, seed 1](https://github.com/cr-gao/tool-stage-admission/blob/results/figures/hardware_20261207/mixed_round1/clustered_timeline.png)

The timeline uses actual worker start/end timestamps; it is not a duration
stack. Throttling accumulates during high-concurrency bursts. Whole-run CPU
averages (clustered K64: 15.68 CPU-equivalents) hide short quota-saturating bursts.
Mean model-call wall time decreases from 1.316 to 1.251 s. This is HTTP/model
wall time, not GPU kernel duration or proof of a particular starving thread.


## 2026-12-07 ? Parser-version reproduction

### Completed reproduction

The reproduction exited successfully. All eight measured runs returned 200/200
correct answers with zero request errors (1,600 total). Changing the executor
to pandas 2.3.3 restored the tool-cap benefit in both paired seeds:

| Executor | Seed | p50 K64 → K20 (s) | p95 K64 → K20 (s) | Throttled periods K64 → K20 |
|---|---:|---:|---:|---:|
| pandas 2.3.3 | 0 | 5.216 → 4.642 | 8.095 → 7.712 | 151 → 0 |
| pandas 2.3.3 | 1 | 5.964 → 5.400 | 9.179 → 8.700 | 152 → 0 |
| pandas 3.1.2 | 0 | 1.391 → 1.385 | 2.413 → 2.432 | 11 → 11 |
| pandas 3.1.2 | 1 | 1.404 → 1.422 | 2.619 → 2.710 | 16 → 15 |

With pandas 2.3.3, K20 lowers p50 by 9.5–11.0% and p95 by 4.7–5.2%.
Mean worker wall time falls from about 2.39 s to 1.60 s; mean worker CPU time
falls from about 1.73 s to 1.60 s. The large wall-minus-CPU gap at K64 largely
disappears at K20, consistent with descheduling/throttling under the shared
quota. Peak worker concurrency falls from 37–38 to 20. Mean model-call wall
time per request falls from about 1.391 s to 1.187 s (14.7%). This is host-side
HTTP/model-call timing, not a GPU kernel measurement.

### Separating parser efficiency from parallelism

After the model/executor services exited, the same CSV and groupby/max operation
were measured in isolated processes. Below are means of four repetitions after
discarding each setting's first repetition:

| Parser | CSV read (s) | Complete tool (s wall) | Complete tool (s CPU) |
|---|---:|---:|---:|
| pandas 2.3.3 default | 1.338 | 1.497 | 1.498 |
| pandas 3.1.2, max_threads=1 | 0.464 | 0.623 | 0.623 |
| pandas 3.1.2, max_threads=6 | 0.114 | 0.272 | 0.704 |

The default modern path was similar to the six-thread setting. Thus even with
parallelism disabled, the modern parser is substantially faster. Parallel reads
further reduce wall time, while increasing CPU work relative to modern serial
parsing. This is not simply a change from one worker to six equally expensive
threads: both parser efficiency and parallel execution changed.

**Conclusion:** pandas-version drift explains the disappearance of the heavy
CPU regime in the new batch. The same machine can reproduce the qualitative
historical contention and K benefit when the older tool stack is restored.
This strengthens the shared-quota interference explanation but does not yet
identify a particular stalled vLLM thread or GPU critical-path interval. Two
seeds and fixed version order remain limitations. Exact historical package
versions are still unverified; this is a controlled mechanism reproduction.

Raw evidence is saved locally in `runs/pandas_reproduction_20261207/`, including
the run manifests, request/worker spans, and isolated parser measurements.

Investigation date: December 7, 2026. Results publication remains pending.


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

## 2026-12-08 — Final mechanism characterization (completed)

Run: `final_20261209_041345` (remote timestamp UTC). All 64 jobs exited successfully. Local measurement archive: `.codex-notes/final-analysis.tar.gz`; extracted records and generated figures: `.codex-notes/final-analysis/`. No commit/push performed. Reproduce with `python -m experiments.run_final_round`; analyze with `python -m experiments.analyze_final_round --input <run> --out <analysis>`.

Setup: RTX PRO 6000 Blackwell 96 GB, Xeon 8470Q, shared 22-core cgroup quota, 110 GiB limit. Qwen3-8B served by vLLM; fixed validated payment operations with two interleaved real LLM interpretations per session. Payments expanded 16x (2,211,776 rows); single-thread native-library settings. Correctness covers deterministic tool outputs, not generated prose. Three repetitions per primary condition; report run-level comparisons, not independent-request significance. Profiler paired p95 changes: -0.18%, +2.07%, +3.04%; median 2.07%, so primary runs retained instrumentation. This short gate does not establish overhead under every load.

### Persistent-worker mechanism diagnostic

Each measured operation executes both payment stages. All K workers complete a warmup behind a barrier. Preload setup is excluded; reload uses warm page cache, not cold disk. Means below average three run means.

| Mode | K | Operation wall s | CPU s | Operations/s |
|---|---:|---:|---:|---:|
| reload | 1 | 1.387 | 1.387 | 0.721 |
| reload | 20 | 1.634 | 1.634 | 12.037 |
| reload | 48 | 4.689 | 2.171 | 10.025 |
| preload | 1 | 1.059 | 1.059 | 0.944 |
| preload | 20 | 1.255 | 1.255 | 15.729 |
| preload | 48 | 3.849 | 1.780 | 12.250 |

At K48 vs K20, reload wall increases 2.87x, CPU cost 1.33x, and throughput falls 16.7%. Preload still shows 3.07x wall and 1.42x CPU, with throughput falling 22.1%. Thus parsing is a material cost but removing it does not remove the concurrency penalty. Preload increases throughput 30.7% at K20 and 22.2% at K48; these are persistent-worker diagnostic gains, not end-to-end session gains.

Cgroup CPU use: reload K20 19.81 cores vs K48 21.87; throttled periods 0% vs 98.7%. Preload: 19.83 vs 21.96 cores; 0% vs 99.1%. The large wall/CPU gap at K48 is consistent with quota-induced off-CPU delay; wall minus CPU is not an exact scheduler-wait measurement. CPU cost also rises, so waiting alone is insufficient to explain slowdown.

Phase-level evidence (reload K20 -> K48, seconds per invocation; read/copy/validate occur twice per operation): parse wall .223 -> .632, CPU .223 -> .291; sort wall .550 -> 1.568, CPU .550 -> .726; join wall .371 -> 1.062, CPU .371 -> .495. Involuntary switches rise from .72 -> 17.12 for sort and .44 -> 11.45 for join. The penalty is distributed across phases, not confined to parsing. Under preload, sort CPU still rises .571 -> .752 and join .377 -> .584. Allocation/page-touch/cache/NUMA effects are plausible contributors to CPU-cost inflation, but this experiment cannot separate them. Minor faults describe page mapping/allocation activity, not cache misses or physical disk reads. Cgroup memory high-water samples averaged about 30–39 GiB for K20/K48, far below the 110 GiB limit; resident capacity and bandwidth contention are different questions.

### Session policy boundary

Calibration selected N32 from N24/32/48. Test rates 3.955 and 6.263 req/s were conservatively derived from finite-run completion rates including startup/drain; they are not measured saturation capacities. Each cell lasts roughly four minutes of offered arrivals, three matched seeds. At 3.955/s all policies have p95 around 3.56–3.63 s. At 6.263/s:

| Policy | Seed40 p95 s | Seed41 | Seed42 |
|---|---:|---:|---:|
| N48 K48 | 6.305 | 3.829 | 4.237 |
| N48 K20 | 5.330 | 3.811 | 4.113 |
| N32 K32 | 4.784 | 3.811 | 3.896 |

K20 improves over N48 K48 by 15.5%, 0.46%, and 2.92%, but tuned N-only is as good or better in every paired seed. This round does not establish a unique N+K advantage over tuned N-only. Benefits depend on operating point and burst-induced concurrent CPU demand; prior overloaded-run evidence must retain its overload qualification. No steady-state claim is made from these finite traces.

### Fixed inference / CPU placement

The inference-only calibration accepted CPUs0–3: p95 .362 s vs unrestricted .364 s. Tools use 20 physical CPUs on the same NUMA node, either overlapping0–19 or separate4–23; shared cgroup quota remains. Three repeats, 120 fixed inference arrivals at 1/s each. Mean run p95: alone .3613 s, overlap K20 .3586, separate K20 .3624, overlap K48 .3582, separate K48 .3621. No meaningful improvement from separate placement appears. This low-rate short-output trace does not support inference CPU protection as the main explanation, and does not rule it out at higher inference demand. Placement constrains tools to 20 CPUs, so these cells do not reproduce the unrestricted K48 quota experiment exactly.

### Final interpretation and limits

The supported story is two components: excessive runnable tool concurrency creates quota/scheduling delay and raises CPU service cost. Sorting/joining remain affected after parsing is removed. K can improve useful CPU throughput by reducing this excessive concurrency, while the value over a global N cap depends on workload balance and load. Cache misses, DRAM bandwidth saturation, and NUMA traffic remain unmeasured; hardware counters unavailable and schedstats disabled. Do not infer zero scheduler wait from exposed zero counters. A specific memory-hierarchy mechanism cannot be claimed. These results narrow the project claims and provide negative controls; a further broad sweep is not required to present the current evidence.

Pending control: the measured N32/K32 versus N48/K20 comparison changes both caps. It ranks those configurations but does not isolate the effect of N. A fixed-K comparison N32/K32 versus N48/K32 is required before attributing any difference to session concurrency. Final controlled runs will also report actual cap binding and stage decomposition.

## 2026-12-09 — Final controlled N/K wrap-up

Run `wrapup_20261209_064808`: 74/74 jobs complete, including two smoke tests. All 110,688 measured sessions passed deterministic tool checks. Four configurations (N48/K48, N48/K32, N32/K32, N48/K20), three offered rates (3.955, 6.263, 9/s), short/report output styles, three paired seeds 60–62, approximately 240 seconds of offered arrivals per cell. Configuration order rotates; results are finite-batch measurements. Actual mean completion tokens per call: short 46.50, report 276.86; zero length finishes. This is controlled real-model interpretation of deterministic CPU tools, not autonomous tool selection.

### Fixed-K comparison and workload dependence

At short-output 9/s, p95 seconds for seeds60/61/62:

| Configuration | Seed60 | Seed61 | Seed62 |
|---|---:|---:|---:|
| N48/K48 | 59.39 | 56.45 | 48.75 |
| N48/K32 | 58.33 | 52.89 | 45.55 |
| N32/K32 | 40.40 | 41.50 | 33.71 |
| N48/K20 | 37.44 | 40.34 | 24.32 |

Keeping K32 and increasing N worsens short-output p95 in all seeds. K32 does not sufficiently protect the CPU budget: N48/K32 tools average 3.51 s versus 2.12 s at N32/K32. N48/K20 adds tool waiting but improves p95 over N32/K32 by approximately 7.3%, 2.8%, 27.9%; median paired gain 7.3%. Completion rates averaged 7.27, 7.34, 7.68, 7.86/s respectively. All are below offered 9/s: retain overload/finite-batch qualification. This is evidence over the tested N32 comparator, not an exhaustive best-N-only guarantee.

Short-output low load is flat; at 6.263/s all p95 values are around 3.9–4.2 s. Most caps barely bind there. At 9/s N48/K20 K is full for about 91.1% of the offered interval; N48/K32 K is full about 13.8%. Cap binding is reconstructed from recorded tool-execution intervals and therefore excludes small dispatch/transport portions of semaphore ownership.

For report output at 3.955/s, N48/K32 p95 is 10.49/10.18/9.90 s versus N32/K32 56.19/52.43/43.60 s. Fixed K, higher N strongly helps. N32 spends about 88.1% of the offered interval at its session cap, with mean N wait 22.42 s; N48/K32 about 6.2%, mean N wait .03 s. Mean LLM time is 7.2–7.4 s per session, versus roughly 1.1 s for short output at low load. Larger N permits more sessions to overlap; the results do not alone establish GPU saturation or a hardware bottleneck. At report6.263/s and9/s, N48 variants also outperform N32 but accumulate queues. At fixed N48, K20/K32/K48 perform similarly: K is almost never full, so the report benefit must be attributed to N, not K.

### Frozen scope of claims

The supported result is workload-dependent decoupling: a low N helps prevent excessive CPU concurrency for short inference, but restricts overlap for longer inference. Independent K allows N48/K20 to perform well in both tested styles. The prior phase/preload experiments establish off-CPU delay plus rising CPU service cost; parsing removal does not eliminate the penalty. The placement negative control does not support inference CPU protection at its low offered inference demand. Cache/DRAM/NUMA mechanisms remain unresolved. Three seeds are reported individually; no request-level independence or universal optimality claim. No further broad experiment search is needed for the final presentation.

Raw backup download: `.codex-notes/wrapup-analysis.tar.gz` (SHA256 `a72a797af3fa33bee9978acf1fff6b09eab16144674b21cd3f5234305f0151b7`). Per-cell archive publication must follow the established `runs/<tag>/<cell>/` layout, with figures separately under `figures/<tag>/`; this tar is local backup only. Automatic per-cell analysis and queue windows reside in the run's `analysis/` and cell directories. Full statistical/figure packaging and publication follow validation of the downloaded payload.

Publication validation: compact per-cell records reproduce all 74 remote analysis rows within 1e-10 tolerance; 110,694 records including smoke match correctness counts. Results use runs/wrapup_20261209_064808 and figures/wrapup_20261209_064808. Original protocol, telemetry, exact executed hashes and reproducibility code references are included. Generated prose/prompts are excluded from compact publication. Full local backup remains preserved.
