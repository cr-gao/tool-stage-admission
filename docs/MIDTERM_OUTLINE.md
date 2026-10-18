# Midterm presentation outline (2026-10-20)

Target: 12-13 slides, plain language, every claim backed by a number from `docs/EXPERIMENT_LOG.md`.

1. **The problem in one picture.** An agent request alternates GPU (LLM turn) and CPU (tool). Serving
   systems give you one knob: max in-flight requests N. Show the per-request stage breakdown figure
   (figures/sweep1/timeline_K4.png): blue LLM, orange waiting for a tool worker, green tool running.

2. **Two knobs, not one.** N caps requests; K caps concurrent tool executions. Raising N to keep the
   GPU busy also raises concurrent CPU work; K lets you cap the CPU side separately, at the cost of
   requests idling in a queue while the GPU has nothing from them.

3. **What is already known (honest).** Choi et al. (Sep 2026) capped tool concurrency at the core
   count: 3.2x better on a CPU-heavy RAG agent, 2.8x worse on SWE-bench. Raj et al. tuned a single
   request-level cap (swept 48-96 against a GPU-knee baseline of 256). Nobody has (a) compared K
   against a tuned N in a co-located GPU+CPU box, (b) checked whether tool-time share predicts the
   benefit, (c) adapted K online. Classic ancestors: SEDA per-stage pools, Breakwater/DAGOR
   queue-delay control, Netflix/Envoy adaptive limits.

4. **Our question, narrowed.** Once N is tuned, does K still buy anything, and where does the gain
   come from (less CPU interference vs. more queueing)? Tool-time share phi is a descriptive variable,
   not a promised threshold.

5. **Testbed.** One box: RTX PRO 6000 Blackwell 96 GB, 22-core CPU quota (cgroup), vLLM 0.31 +
   Qwen3-8B (thinking off, hermes tool parser), LangGraph ReAct agent, tool executor service with a
   FIFO limiter and a process pool, open-loop Poisson load generator. 26 unit tests. Two task families:
   TPC-H SQLite lookups (light) and pandas analysis over a 5M-row CSV (heavy). All answers checked
   against references; every run so far is 100% correct with zero errors.

6. **Unloaded tool-time share.** lookup 0.9%, analysis/small 3%, analysis/large 62% (tool exec 1.4 s
   is parsing a 103 MB CSV; LLM turns total 1.1 s). This brackets the range in prior work (Raj 12-88%,
   Choi 10-62%, IISWC'26 Claude Code 2-29%).

7. **Light family under load: nothing moves.** At 20 req/s the lookup family (phi 0.5%) is flat at p50
   0.64-0.66 s across N in {32, 64} x K in {4, 16, 64}; the tool stage uses ~1 core and the limiter adds no
   measurable overhead. This is the inference-dominated control the proposal promised.

8. **K too small is just a queue.** figures/sweep1/latency_vs_k.png: at 4 req/s, K=1 gives p95 64 s,
   K=8 and above are flat at the unloaded latency. Offered tool load is 4 x 1.4 = 5.6 busy workers, so
   the knee is where it should be. No interference at this load (tool exec and LLM time flat).

9. **Interference appears at 20 req/s.** 28 busy workers wanted, 22 cores available. With N=64 and K
   unlimited: tool exec 1.45 -> 2.36 s (+63%), LLM turn 1.10 -> 1.44 s (+35%), CPU 19.2 cores, 142
   throttled periods, GPU never idle. The LLM slowdown with a busy GPU is the CPU-starvation
   mechanism, measured on our box.

10. **N alone vs K alone vs both (grid1).** N x K heatmap at 20 req/s (figures/grid1_large_r20/grid.png)
   plus the two stage-breakdown figures (timeline_N32_K64.png vs timeline_N64_K20.png). Numbers (mean over
   3 seeds, p50 / p95): no limit N=64,K=64 5.77 / 8.57; best N-only N=32..48 4.87-4.97 / 7.57-8.37; N=64,K=20
   4.38 / 7.04; N=48,K=20 4.36 / 7.01. Ordering holds in every seed. Why: N=32 makes requests wait 2.3 s at
   the door, including the GPU-only part of their work; K=20 makes them wait ~1.2 s only for a tool worker
   while LLM turns keep flowing, and keeps tool exec at 1.5 s / LLM at 1.2 s instead of 2.8 s / 1.7 s.
   K=20 on a 22-core quota is the knee: K>=24 triggers quota throttling (130+ periods per run).

11. **What we have not done yet.** Only 3 seeds x 200 requests per cell (no confidence intervals yet),
    medium fixture, the CPU-isolation ablation (pin vLLM to reserved cores, same total
    budget), lookup+analysis mixes, adaptive K. Caveat: the 22-core quota is a cgroup quota over 208
    hardware threads, not dedicated cores.

12. **Plan to the final.** Oct 23 - Nov 1 full pilot with repeats and both families; Nov 2-15 held-out
    tuned-N vs tuned-(N,K), benefit-region map over rate x fixture, CPU-isolation ablation; Nov 16-22
    adaptive K only if the static map shows distinct optimal K across mixes; Dec artifact release.

13. **AI assistance disclosure** as required by the course policy.
