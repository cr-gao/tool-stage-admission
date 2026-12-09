# Final presentation guide: CPU tool-stage admission for LLM workflows

CS 395T: Hardware-Software Co-design for Cloud and Datacenters. Authors: Chenrui Gao and Lingxiao (UT Austin Computer Science master's students). This is the final story and evidence guide; the chronological record remains [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md). Suggested presentation language: English, with Chinese reasoning notes below. Target: approximately 10 minutes, 3 minutes introduction/setup and 7 minutes results/interpretation. Scale timing if the final course slot differs.

## 1. The claim to lead with

**Session concurrency and CPU-tool concurrency serve different purposes. Separating them can preserve LLM overlap while limiting excessive CPU work, but the benefit depends on workload balance and offered load.**

中文主线：提高 N 可以让更多 session 的 LLM/tool 阶段交错执行，但也可能放进过多 CPU work。降低 N 能减轻 CPU 压力，却可能限制较长 inference 的 overlap。独立 K 允许保留较高 N，并在 CPU demand 高的时候约束工具并发。我们通过固定 N、固定 K、改变 LLM demand 和阶段诊断验证这条故事。

Three contributions to emphasize:

1. A reproducible colocated serving harness with separate global/session admission N and CPU-tool admission K, actual arrival/stage timestamps and reference checks.
2. A characterization separating off-CPU delay from increased CPU service cost, including parser-version, native-thread, reload/preload and CPU-placement controls.
3. Controlled N/K evidence showing workload-dependent tradeoffs. N48/K20 beats the tested N32/K32 comparator in all three short-output overloaded seeds, while high N helps longer inference and K is largely inactive there.

Do not claim a new scheduling primitive, universal optimality, an adaptive controller, direct cache/DRAM attribution, or autonomous-agent benchmark accuracy.

## 2. Terminology and deployment

| Term | Exact meaning |
|---|---|
| N | Maximum admitted sessions, held across worker startup and all tool/LLM stages |
| K | Maximum concurrent CPU tool executions; waiting occurs before a tool starts |
| N-only | K is nonbinding; K>=N suffices for these sessions with serial tool calls |
| N wait | Admission wait after the load generator wakes, before acquiring N |
| K wait | Tool-stage queue time before entering the K-limited execution interval |
| Wall time | Elapsed real time, including time when the process is not executing |
| CPU time | Process CPU consumed while executing; memory stalls while scheduled can contribute |
| Scheduled-arrival latency | Completion minus scheduled arrival; includes load-generator lateness |
| Completion rate | Completed sessions divided by finite batch span, including drain; not SLO goodput |
| Cap binding | Observed concurrency reaches the cap; reconstructed tool execution spans omit small dispatch/transport portions of limiter ownership |

N=K does not mean there is no global admission limit. It means K imposes no additional restriction given serial tools and at most N active sessions. A large nominal N does not prove many tools run simultaneously: measure actual occupancy.

Original/midterm path: `agentserve/agent.py` uses LangGraph; tools call a FastAPI executor with a FIFO limiter/process pool; `agentserve/loadgen.py` issues open-loop Poisson arrivals. Final controlled path: `experiments/real_sessions.py` uses an async session semaphore N and tool semaphore K, persistent per-session Python subprocesses, and real OpenAI-compatible calls to local vLLM. It runs fixed validated tools rather than letting the model generate Python. Do not label the final measurements as the unchanged midterm LangGraph implementation.

Final flow:

```text
Poisson scheduled arrival -> wake -> acquire N -> start Python worker
  -> acquire K -> parse/copy/sort/groupby/validate -> release K -> real LLM call
  -> acquire K -> parse/copy/aggregate/join/validate -> release K -> real LLM call
  -> finish worker/session -> release N
```

Workers preload libraries, restrict filesystem view with chroot, drop privileges, and use resource limits. These controls are benchmark isolation, not a general hostile-code sandbox guarantee. Inputs are immutable hardlinks sharing page cache; DataFrames/process state are per session. Worker startup, imports, tokenization and inference support consume CPU outside K. See [session_worker.py](../experiments/session_worker.py), [real_sessions.py](../experiments/real_sessions.py), [payment_phases.py](../experiments/payment_phases.py).

## 3. Configuration card for the final slides

| Item | Final mechanism/wrap-up configuration |
|---|---|
| Host | AutoDL; RTX PRO 6000 Blackwell 96 GB; Xeon Platinum 8470Q |
| CPU/memory allocation | Shared 22-CPU-equivalent cgroup quota, 110 GiB memory; not 22 exclusive physical cores |
| Model | Qwen3-8B via vLLM, thinking disabled; model-call latency is not GPU kernel time |
| Server knobs | max model len 16,384; max sequences 64; GPU memory utilization .85; localhost port8000 |
| Worker threading | OMP/OPENBLAS/MKL/NUMEXPR threads1; pandas max_threads1 where supported |
| Data | DABstep public payments source, 138,236 rows repeated16x = 2,211,776 rows; four columns |
| Task | Two deterministic data-analysis tools, each followed by real model interpretation |
| Validation | Deterministic row/group/sort/sum/join invariants in final helper; generated prose ungraded |
| Wrap-up policies | N48/K48, N48/K32, N32/K32, N48/K20 |
| Offered arrivals | Poisson rates3.9553666836,6.2626639157,9/s; about240s offered arrivals/cell |
| Repeats | Paired seeds60,61,62; rotated configuration order; 72 formal cells +2 smoke cells |
| Model demand | Short: max96 tokens/call; report: max384; actual means46.50 and276.86 tokens/call; zero length finishes |
| Measurement | Session/stage monotonic times, CPU time, faults/context switches, cgroup counters/PSI; GPU telemetry every2s and host-visible MHz every5s |
| Availability limits | PMU unavailable; schedstats disabled on final host; affinity does not divide shared quota |

Source dataset revision: `50d94eb1ae2e7ee5fe15fd58f417b5d996cec48d`, CC BY4.0. Repetition increases volume, not independent transaction diversity. These are not official DABstep tasks. Earlier confirmation had fewer output invariants; do not retroactively assign the final helper's validation to all older runs. Exact code/data provenance and omissions are recorded per results tag. Wrap-up reused the prepared input directory; it did not capture a new independent input-file hash.

## 4. Evidence progression after midterm

| Stage | Question and configuration | Finding | Use in talk |
|---|---|---|---|
| Parser reproduction | Same CSV/groupby; pandas2.3.3 vs3.1.2; paired K64/K20 | Legacy p95 improves4.7–5.2%; modern stack is much faster and benefit disappears | One backup slide: workload cost depends on software stack |
| Isolated parser | Legacy vs modern1/6 threads | Complete tool wall/CPU:1.497/1.498s, .623/.623s, .272/.704s | Efficiency and native parallelism both changed |
| Heterogeneous mix | N48,20req/s,50/50 small/large; shuffled vs blocks of40;2 seeds | Clustered small-request p95 improves7.9%,18.4%; shuffled effect negligible | Bursts matter beyond average mix; actual timestamp timeline |
| CPU characterization | 130 jobs; CSV/groupby, preloaded groupby, SQLite; process/native-thread sweeps; no LLM | At K20->32 throughput falls8.9%,4.0%,22.2%; high native-thread counts can hurt | Establish scheduling/service-cost hypotheses; profiler limitations in appendix |
| Heavy real-LLM confirmation | N48,K48/20;6 paired high-load seeds,4800sessions/cell,16req/s; lower-load and unprofiled controls | Median paired p95 gain16.9%; all85,296 sessions including warmup correct | Sustained positive evidence, explicitly overloaded |
| Final mechanism | K1/20/48 x reload/preload x3 repeats; placement control; initial N-only comparison | Preload retains penalty; placement near-flat; initial comparison changed both N and K | Mechanism and the reason fixed-K comparison was needed |
| Final controlled wrap-up | Four N/K settings x3 rates x2 output demands x3 seeds | Fixed-K N effect reverses with LLM demand; N48/K20 works well across tested styles | Main final result |

Discarded small-data/generated-code/context-budget pilots informed engineering fixes but are not positive experimental evidence and are not published as successful benchmarks. Automated context budgeting and worker integration gates are implementation improvements, not separate performance results.

## 5. Main result: separate the N effect from the K effect

Short output, offered9/s, scheduled-arrival p95 seconds:

| N/K | Seed60 | Seed61 | Seed62 |
|---|---:|---:|---:|
| 48/48 |59.39|56.45|48.75|
| 48/32 |58.33|52.89|45.55|
| 32/32 |40.40|41.50|33.71|
| 48/20 |37.44|40.34|24.32|

**Fixed K32:** N48 is worse than N32 in all seeds. More sessions increase competing CPU work; mean tool wall is3.51s vs2.12s. **Fixed N48:** K32 is insufficient; K20 lowers the execution burden at the expense of tool waiting. **Tested deployment comparison:** N48/K20 beats N32/K32 by7.3%,2.8%,27.9% paired p95, median7.3%. Mean completion rates for the four rows are7.27,7.34,7.68,7.86/s. All remain below offered9/s: queues grow and finite-batch drain matters. This is not stationary p95.

Short output at3.96/s is flat, p95 about3.6–3.8s; at6.26/s p95 is approximately3.9–4.2s. Most caps barely bind there. At9/s, K20 is occupied at its cap about91.1% of offered time; K32 under N48 about13.8%.

Longer report output, offered3.96/s, fixed K32:

| N/K | Seed60 p95 | Seed61 | Seed62 |
|---|---:|---:|---:|
|32/32|56.19|52.43|43.60|
|48/32|10.49|10.18|9.90|

N32 is full about88.1% of offered time, with22.42s mean N wait; N48/K32 about6.2%, with.03s N wait. LLM calls total roughly7.2–7.4s/session instead of1.1s in short-output low load. Higher N permits overlap. At fixed N48, K20/K32/K48 are similar because K rarely binds. The longer-output benefit is an N effect. At the two higher report rates N48 still helps, but all variants accumulate queues.

Presentation conclusion: **A low global cap that protects CPU-heavy short workflows can restrict longer-inference overlap. Independent tool admission allows a higher global cap while protecting CPU-heavy phases.** No exhaustive N/K optimization was performed; N32 was a calibrated candidate, not the guaranteed best N-only cap for both styles. The comparison changes prompts, output lengths and later context together, so call it an LLM-demand intervention, not a pure token-count-only experiment.

## 6. Mechanism: two costs, distributed across phases

Persistent-worker diagnostic: one operation includes both payment stages; initialization/warmup excluded; three repeats of45s measurement. Reload is warm-page-cache parse, not cold disk.

| Mode/K | Wall s/op | CPU s/op | Operations/s |
|---|---:|---:|---:|
|reload/1|1.387|1.387|.721|
|reload/20|1.634|1.634|12.037|
|reload/48|4.689|2.171|10.025|
|preload/1|1.059|1.059|.944|
|preload/20|1.255|1.255|15.729|
|preload/48|3.849|1.780|12.250|

At K48 there is both a large wall/CPU gap and increased CPU cost. Reload throughput falls16.7% from K20; preload falls22.1%. Removing parsing improves throughput but does not remove high-concurrency slowdown. Sort CPU increases.550->.726s and join.371->.495s in reload; with preload they still increase.571->.752s and.377->.584s. Involuntary switches rise sharply. Minor faults describe page allocation/mapping activity, not LLC misses.

The diagnostic K20 consumes about19.8 CPU equivalents without quota throttling; K48 reaches21.9 with about99% throttled periods. In the earlier sustained end-to-end confirmation, **both** K settings throttle about99% of periods: p95 improvement there accompanies lower CPU PSI42.73->22.72%, CPU cost1.914->1.736s and wall3.457->2.268s, not fewer throttled periods. These are different experiments and must not be collapsed into one explanation.

The supported mechanism is excessive CPU concurrency causing off-CPU delay plus CPU service-cost inflation. Wall minus CPU is not exact scheduler wait. Frequency, cache, bandwidth, allocation and kernel work remain unseparated contributors to CPU cost. Capacity/reclaim and disk reads have little supporting evidence in the warmed tests; that does not rule out bandwidth contention.

Native-thread backup: modern CSV at K8 gains from1->6 threads (11.903->21.858ops/s), but at K20 throughput drops26.935->17.729 and at K32 drops22.940->13.706. Process cap K alone does not describe runnable CPU demand. High-concurrency procfs sampling in that earlier round took seconds despite a200ms target; treat it as exploratory, not a uniformly low-overhead performance curve.

## 7. Negative control: inference-support CPU placement

Fixed requests at1/s,120 requests/cell,3 repetitions; inference affinity CPUs0–3 passed inference-only calibration (.362s p95 vs unrestricted.364s). Tools use20 same-NUMA physical CPUs, either0–19(overlap) or4–23(separate), shared quota.

Mean per-run inference p95: alone.3613s, overlapK20.3586, separateK20.3624, overlapK48.3582, separateK48.3621. No meaningful isolation improvement. This low-demand trace does not support inference CPU protection as the main mechanism; it does not exclude it at higher demand. Restricting tools to20 CPUs also changes scheduling relative to unrestricted phase tests. Do not claim GPU kernels accelerated from model-call wall time or GPU utilization alone.

## 8. Suggested 10-minute slide sequence

| Slide | Time | Message and visual |
|---|---:|---|
|1. Question and contribution|0:25|Can CPU-stage admission improve colocated LLM workflows? One-sentence claim|
|2. Workflow and bottlenecks|0:50|CPU tools alternate with inference; deployment flow diagram|
|3. Two controls|0:45|N covers session, K covers tool; explain N=K and fixed-variable comparisons|
|4. Testbed and evidence design|1:00|Configuration card; original agent path vs controlled final workflow; correctness scope|
|5. Sustained cap benefit|0:45|Heavy confirmation: six paired seeds, median16.9%; label overload|
|6. Fixed-K comparison|1:00|Short-output9/s four settings; increasing N with K32 hurts|
|7. Change LLM demand|1:00|Report3.96/s N32/K32 vs N48/K32; N wait explains reversal|
|8. What caps actually do|0:55|Stage decomposition and occupancy from wrap-up; K inactive for report|
|9. Why tools slow down|1:05|Wall and CPU curves; quota counters and phase CPU costs|
|10. Remove parsing|0:55|Reload/preload: benefit persists; sort/join evidence|
|11. Alternative explanation|0:40|Placement negative result and hardware-attribution limits|
|12. Conclusion and disclosure|0:40|Workload-dependent decoupling, measured boundaries, AI disclosure|

Total10:00. Slides1–4 are3:00; results/conclusions7:00. Related work can be a brief sentence on slide3 and an appendix using the existing research notes. Do not repeat their unverified novelty absolutes or external numeric claims without checking primary sources. Main result is measurement/characterization of the two controls, not invention of admission control.

Useful backups: parser drift; same-mix clustering timeline; native-thread sweep; full six-panel wrap-up; queue growth/drain; resource limitations; implementation and reproducibility; classical stage-based admission and agent-serving literature.

## 9. Figure and evidence map

All paths below live on the separate results branch. Pinned publication: [fd78b1d](https://github.com/cr-gao/tool-stage-admission/tree/fd78b1d).

| Evidence | Results path |
|---|---|
|Parser reproduction|`runs/pandas_reproduction_20261207/`|
|Mixture/bursts|`runs/mixed_20261207/`, `figures/hardware_20261207/mixed_round1/`|
|CPU/native-thread round|`runs/cpu_characterization_round1/`, `figures/cpu_characterization_round1/`|
|Long-run confirmation|`runs/heavy_confirmation_20261208/`, `figures/heavy_confirmation_20261208/confirmation.png`|
|Phase/preload|`runs/final_20261209_041345/`, `figures/final_20261209_041345/phase_cost.png`|
|Placement|`figures/final_20261209_041345/placement.png`|
|Final N/K matrix|`runs/wrapup_20261209_064808/`, `figures/wrapup_20261209_064808/paired-policy.png`, `summary.csv`|

The published paired-policy figure is a six-panel overview; split panels for readability on main slides. Produce stage/occupancy/queue plots from archived session records and queue-windows.json; these are slide-production work, not missing experiments. A duration stack combines accumulated stage times and must be labeled as such; chronological timelines must use actual timestamps. If showing requests81–120, note that earlier requests can already occupy N/K, explaining initial waits. Use paired-seed points rather than pooled-request significance tests. Label per-call versus two-call/per-session metrics consistently.

Recompute in a code checkout with a separate results checkout:

```bash
python -m experiments.analyze_wrapup_round --input <results>/runs/wrapup_20261209_064808 --out <results>/figures/wrapup_20261209_064808
python -m experiments.analyze_final_round --input <results>/runs/final_20261209_041345 --out <results>/figures/final_20261209_041345
python -m experiments.analyze_heavy_confirmation <results>/runs/heavy_confirmation_20261208 --figures <results>/figures/heavy_confirmation_20261208
```

[run_wrapup_round.py](../experiments/run_wrapup_round.py) contains the fixed final matrix; [run_final_round.py](../experiments/run_final_round.py) the mechanism round; [run_heavy_round.py](../experiments/run_heavy_round.py) confirmation. Launchers assume the documented prepared Linux environment/model/input directories; they are not one-command clean-machine provisioning. Exporters preserve compact measurements and exact executed-source hashes; code reference commits can be post-run packaging commits. No code/data history merge is needed.

## 10. Questions to prepare for

- **Why not lower N?** It helps the short CPU-heavy regime, but long-inference sessions occupy slots longer. Fixed K32 provides direct evidence of the reversal. N48/K20 is a useful tested compromise, not proven universal optimum.
- **Why K20 on a22-core quota?** It leaves some concurrency headroom for non-tool CPU work and worked empirically. Quota is time budget, not exclusive cores; native threads and workload phases alter demand.
- **Is contention just throttling?** Off-CPU delay is important; CPU seconds per operation also increase. Long confirmation improves even with almost identical throttled-period fractions.
- **Did you measure cache misses?** No. Phase timings, CPU time and faults do not identify LLC/DRAM bottlenecks.
- **Are gains caused by less LLM output?** Within each final style requests/prompts and token budgets are controlled; actual tokens and finish reasons are recorded. Changing styles intentionally changes LLM demand. Interpretation remains ungraded.
- **Why are some latencies enormous?** Offered rate exceeds finite-batch completion rate, so upstream queues grow. Include queue/drain plots; never call these stationary tail latencies.
- **How realistic is the workload?** Public payment data and familiar dataframe operations with real model calls; expanded volume and fixed tool programs provide controlled repeatability. No broad production-agent generalization.
- **What remains unfinished?** Adaptive K, heterogeneous multi-round production traces, broader N tuning, dedicated CPU/PMU causal isolation. These are future work, not implemented claims.

AI disclosure for presentation/report: Claude Code was used for code assistance; Codex was used for code assistance, experiment orchestration/analysis, documentation and presentation planning. The earlier midterm report used Codex for report writing. State actual contributions transparently rather than reusing a narrower outdated disclosure.
