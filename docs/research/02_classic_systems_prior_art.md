# Classic-systems prior art for tool-stage admission control
Survey date: 2026-10-17. Produced by a research subagent; all items verified against linked pages.

## A. Staged / per-stage concurrency
- SEDA (Welsh, Culler, Brewer, SOSP'01): stages with own bounded thread pools + queues; thread-pool controller adds a thread when queue > threshold (Haboob: sample 2 s, >100 entries, max 20/stage, remove after 5 s idle). Direct ancestor of "tool stage with its own K". https://www.cs.princeton.edu/courses/archive/fall04/cos518/papers/seda.pdf
- Welsh & Culler USITS'03 "Adaptive Overload Control for Busy Internet Servers": per-stage admission targeting p90 latency; AIMD on err=(cur-target)/target with dead band. https://www.usenix.org/conference/usits-03/adaptive-overload-control-busy-internet-servers
- Flash (Pai et al., ATC'99): event core + bounded helper pool for blocking work (AMPED). Our GPU loop = event core, tool workers = helpers.
- Capriccio (SOSP'03): resource-aware scheduling throttles threads at resource-saturating nodes.
- Cohort scheduling (Larus & Parkes, ATC'02): staging for locality.
- Production per-stage pools: Cassandra concurrent_reads/writes (default 32) + nodetool tpstats; Kafka num.network.threads=3 / num.io.threads=8; HDFS handler.count. Every mature server exposes the knob we propose; novelty = applying to agent tool stage and adapting it.
- Little's law: K_static = lambda_tool * E[S_tool]; Goetz pool sizing N = N_cpu * U * (1 + W/C). Netflix README premise "Limit = RPS * Latency".

## B. Adaptive concurrency controllers (templates for adaptive K)
- Netflix concurrency-limits (https://github.com/Netflix/concurrency-limits; blog "Performance Under Load" 2018). VegasLimit: queue_use = limit*(1 - RTT_noload/RTT); alpha=3log10, beta=6log10. Gradient2Limit: gradient = clamp(1.5*longRtt/shortRtt, 0.5, 1); newLimit = limit*gradient + 4; EMA 0.8/0.2; no growth when inflight < limit/2. BlockingAdaptiveExecutor = thread pool whose size tracks the limit (exactly our mechanism).
- Envoy adaptive concurrency filter: periodic minRTT probe (pins to min_concurrency, causes 503 bump); gradient=(minRTT+B)/sampleRTT; headroom sqrt(limit). Issue #7789 says "~gradient2 from Netflix".
- Google SRE book ch.21: client adaptive throttling (requests > K*accepts), executor load average vs cores, criticality.
- Amazon Builders' Library load shedding: bounded queues with max queue wait, goodput vs throughput, inter-stage queues as hidden queueing.
- DAGOR (Tencent/WeChat, SoCC'18): signal = average queueing time over 1 s/2000 req window, threshold 20 ms; queueing time beats response time (shedding at 750 vs 630 QPS); cut ~5% fast, admit ~1% slowly. => Use tool-queue wait, not E2E latency, as the K signal.
- Breakwater (OSDI'20): credits updated per RTT from queueing delay d_m vs target d_t: if d_m<d_t: C += A; else C *= max(1 - beta*(d_m-d_t)/d_t, 0.5). Robust to parameter choice where SEDA is not. Converges <20 ms vs DAGOR 500 ms, SEDA 1.58 s.
- Protego (NSDI'23): marginal-throughput signal for lock-contention overload; alt "hill-climb K on tool goodput".
- TCP Vegas (1995): ancestor of VegasLimit.
- "ORCA" as overload-control paper: not verifiable; only gRPC ORCA cost-reporting protocol exists.

## C. Interference / colocation (why uncontrolled tool concurrency hurts the engine's CPU side)
Heracles ISCA'15; PARTIES ASPLOS'19; Caladan OSDI'20; Bubble-Up MICRO'11; Quasar ASPLOS'14; CPI^2 EuroSys'13; Tail at Scale CACM'13.

## D. LLM serving (all admit into the GPU engine only; none models a CPU tool stage)
Orca OSDI'22; vLLM max_num_seqs/preemption; Llumnix OSDI'24; Sarathi-Serve OSDI'24; DistServe OSDI'24 (separates GPU stages; we separate the CPU stage); Andes; QLM SoCC'24; AlpaServe OSDI'23.

## E. Methodology
- Open vs Closed (Schroeder, Wierman, Harchol-Balter, NSDI'06): agent workload is partly-open (sessions arrive open-loop, each session is a closed loop). Must state explicitly.
- Coordinated omission (Gil Tene): load generator must issue on schedule; HdrHistogram correction.
- Jackson networks / Harchol-Balter textbook ch.19 for two-station network with feedback routing.

## Top-5 additions to related work
1. SEDA + USITS'03  2. Breakwater  3. DAGOR  4. Netflix/Envoy limiters  5. Open-vs-Closed + coordinated omission.

## Adaptive-K controller (NOT adopted yet; see docs/PLAN.md)
The subagent recommended a Breakwater-style AIMD on tool-queue wait d_m. Review rejected this as the sole signal: Breakwater measures queueing at the server (the overloaded resource), while our FIFO wait sits before the K gate and grows when K is too small even with idle cores (16 jobs x 1 s on 16 cores: K=4 mean wait 1.5 s, K=2 3.5 s, K=1 7.5 s). Controller is to be chosen after the static response is measured; candidate signals are tool service-time inflation + CPU headroom + queue occupancy together. Kept for reference:
- if d_m < d_t: K += A (A in 1..sqrt(K)); else K *= max(1 - beta*(d_m-d_t)/d_t, 0.5)
- dead band around d_t (Envoy buffer_pct), EMA smoothing 0.8/0.2, no-raise guard when inflight < K/2, clamp [K_min, K_max] with K_max from Little/Goetz CPU budget, asymmetric cut-fast/recover-slow (DAGOR).
- optional secondary signal: Protego-style goodput plateau, or CPI on engine threads.
