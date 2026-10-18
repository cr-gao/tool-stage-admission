# Literature survey: agent serving, tool-stage bottlenecks, admission control
Survey date: 2026-10-17. Produced by a research subagent; numbers are the papers' own.

## Headline
Two papers already cap concurrent tool executions for agents:
1. Choi et al., "Not All AI Agents Are Equal" (arXiv 2609.19947, Sep/Oct 2026): "CPU-aware tool admission" = cap concurrent tool executions at allocated core count, queue the rest. 3.23x lower latency on HotpotQA (62% local tool time), 2.76x HIGHER on SWE-bench (39%). Fixed K, remote Gemini API replayed (no GPU, GPU idleness unobservable), single rate 0.5 req/s, no threshold, no adaptive K, no code.
2. Raj et al., CPU-centric (arXiv 2511.00739 v3, Apr 2026): COMB cap Ncap vs baseline N=256, where 256 is the knee of the GPU throughput-vs-batch curve (Sec 5.2) and Ncap was swept over 48/64/82/96 before picking 64 as the queueing-vs-service-time balance; MAS per-request-type caps 64/32/128 with FCFS queues. So request-level cap tuning is already studied. Caps are static and request-level, never a second tool-stage knob; no code.

Still open: (a) tool-stage K as a second knob after global N is tuned, in co-located vLLM+CPU; (b) whether phi predicts the benefit boundary (Choi's 62/39/10.5% are per-task-family averages with different tools, not a controlled phi sweep, so they do NOT bracket a threshold); (c) adaptive K under non-stationary mix; (d) LangGraph+vLLM+SQLite/pandas regime (low-to-mid phi) unmeasured.

## Tool-time fraction data points (for phi sweep anchoring)
- Raj et al.: RAG 81-89%, Toolformer 12%, web agent 40-55%, ChemCrow 53-88%, SWE-Agent 25-65%. rho_CPU>1.5 under over-subscription vs 0.89-1.13 with COMB. Poisson 9-15 req/s; ON/OFF bursty every 32 req; pLLM=0.25/0.5/0.75.
- AgentSysBench (arXiv 2608.15127, Aug 2026): non-LLM dominates 5/10 apps; 8 Codex sandboxes sharing 128 CPUs 1.22x slower vs isolated 16-CPU sets; Claude Code LLM up to 90% (BI/DB tasks) vs tool up to 84% (ETL). Code promised, not released.
- Choi et al.: RAQA 62%, web 10.5% local, coding 39%. Latency growth 0.5->6 req/s: HotpotQA 13.1x, QASC 1.04x.
- TraceLab (arXiv 2606.30560; code https://github.com/uw-syfi/TraceLab.git): ~4300 Claude Code/Codex sessions; per-step LLM 40.7% / tool 59.3%; tool P50 0.1-0.3 s, P99 3+ min; ~4% of calls = ~85% of tool time (heavy tail -> FIFO HoL blocking caveat).
- IISWC 2026 (arXiv 2605.26297; figshare data): Claude Code on vLLM, LLM 71-98%, tools 2-29%; DABStep (data analysis!) 96-98% LLM.
- Aries (arXiv 2607.29069; code https://github.com/hyscale-lab/aries): tool 13-48% of E2E; sandbox CPU idle >80% overall but <20% during tool calls.
- Continuum (arXiv 2511.02230, ICLR 2026; code https://github.com/Hanchenli/vllm-continuum): tool mean 925 ms SWE / 1923 ms BFCL, heavy tail.
- Azure/BurstGPT/Mooncake traces: no tool info at all.

## Mechanistic support for H1 CPU-interference term
- Chung et al. IISWC 2026 (arXiv 2603.22774): CPU starvation of vLLM-class engine (launch, tokenization) inflates TTFT 1.47-7.11x; worse for agentic contexts. Multi-GPU setup: motivation only, not a verified single-GPU mechanism.
- AgentSysBench sandbox sharing 1.22x; Raj rho_CPU>1.5.

## GPU-side agent serving (orthogonal; cite as "serve the program not the request")
Autellix 2502.13965 (no official code); Parrot OSDI'24 (github.com/microsoft/ParrotServe); Continuum; Tempo/JITServe 2504.20068; Teola/Ayo ASPLOS'25 (github.com/NetX-lab/Ayo); Hermes 2506.14851 (TACO 2026); KVFlow NeurIPS'25; InferCept ICML'24; Conveyor 2406.00059 (github.com/conveyor-sys/conveyor; notes short tools like DB lookups gain nothing from overlap); Alto; AIOS (github.com/agiresearch/AIOS); Murakkab OSDI'26; Justitia; ThunderAgent 2602.13692 (github.com/Agentic-Kinetics/ThunderAgent); Nalar 2601.05109 (UT Austin, Akella group); CONCUR 2601.22705 (KV-driven agent-level admission); MORI 2606.00866; PASTE 2603.18897 (LLM-side admission queue gated by engine pressure: mirror image of our tool gate); SpecBox 2607.23933 (sandbox prewarm); AOSpec 2608.00881.

## Suggested related-work sentence
"Choi et al. and Raj et al. show that capping concurrent CPU tool executions can help (CPU-bound RAQA, 3.23x) or hurt (SWE-bench, 2.76x) depending on workload, but both use fixed caps, neither measures GPU idleness induced by tool-stage queueing in a co-located deployment, and neither identifies the tool-time fraction at which a tool-stage limit stops mattering."
