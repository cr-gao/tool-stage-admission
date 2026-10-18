# Reusable open-source infrastructure (surveyed 2026-10-17)
Produced by a research subagent; repo facts pulled from GitHub API that day.

## Load generators
No off-the-shelf tool drives an agent (multi-step, real tool execution) open-loop. vllm bench serve (`--request-rate`, `--burstiness`, `--max-concurrency`), GuideLLM, NVIDIA AIPerf (genai-perf deprecated), k6 constant-arrival-rate all hit raw /v1/chat/completions. llmperf archived. => Write a ~100-line asyncio open-loop Poisson generator (`random.expovariate(rate)` + `asyncio.create_task(run_agent(...))` without awaiting). Keep `vllm bench serve` as the raw-LLM baseline.

## LangGraph
- ToolNode sync path honors `max_concurrency` via ThreadPoolExecutor; ASYNC path uses bare `asyncio.gather` (no cap). `create_react_agent` deprecated in v1 -> `langchain.agents.create_agent`.
- `ToolNode(wrap_tool_call=..., awrap_tool_call=...)` is the sanctioned per-call hook.
- Preferred: tools are thin `httpx.AsyncClient` calls to a separate tool-executor service, so K is enforced in one place and the pool's CPU is isolable (cgroup, py-spy).
- Run agents with `graph.ainvoke` inside `asyncio.create_task`; carry `request_id` in `config["metadata"]`/`run_id`.
- OTel: OpenInference `openinference-instrumentation-langchain` + Arize Phoenix (localhost:6006, no account), or LangSmith `LANGSMITH_OTEL_ONLY=true`. Set global TracerProvider before importing LangChain.
- Qwen3 on vLLM: `--enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3`; per-request `extra_body={"chat_template_kwargs": {"enable_thinking": False}}`. Known hermes-parser bugs (#17790, #19056); use non-streaming, smoke-test 20 tasks first.

## vLLM observability
- /metrics: vllm:num_requests_running, num_requests_waiting, kv_cache_usage_perc, request_queue_time_seconds, time_to_first_token_seconds, e2e_request_latency_seconds, request_prefill/decode_time_seconds. No GPU-util metric.
- Per-request OTel spans: `--otlp-traces-endpoint http://localhost:4318/v1/traces` (+ `OTEL_EXPORTER_OTLP_TRACES_PROTOCOL=http/protobuf`), `--collect-detailed-traces all`; vLLM honors incoming `traceparent`, so engine span joins the agent trace. Attributes gen_ai.latency.time_in_queue / time_to_first_token / e2e / time_in_model_prefill / decode.
- GPU idle: primary = engine idle fraction (samples with num_requests_running==0 at 100-200 ms); cross-check `nvidia-smi dmon -s u -d 1` (sm% overstates), DCGM 1001/1002 if available.

## Admission control
- Simplest: FastAPI + `anyio.CapacityLimiter(K)` (total_tokens resizable at runtime, FIFO wake) + `ProcessPoolExecutor(max_workers=K_MAX)`; record t_enqueue/t_start/t_end -> `queue_wait_s`, `exec_s` on a `tool.exec` span with request_id, tool_name, pool_k. For a visible queue-depth gauge use asyncio.Queue + K consumers instead.
- Netflix concurrency-limits (Java, no Python port), Envoy gradient controller (~40 lines to reimplement), Aperture (skip).

## Task sources
- InfiAgent-DABench: 257 dev Qs, 68 CSVs, 62 MB (largest 8.8 MB), closed-form `@answer_name[value]`, 3 difficulty levels. Data CC BY-NC 4.0. https://github.com/InfiAgent/InfiAgent, HF infiagent/DABench
- TPC-H SQLite SF0.01 (11.6 MB) via https://github.com/lovasoa/TPCH-sqlite; DuckDB `tpch_answers()` oracle; SF 0.1/1 to make the SQL tool heavier.
- TableBench (886 cases, 1.4 MB JSONL) as third source. Spider/BIRD heavier; DA-Code needs Docker; DSBench needs GPT judge (avoid).

## Testbeds to fork
None provides agent-level open-loop load + real tool executor. AgentSysBench, XPerf, Raj et al., Autellix: no repos. aa-agentperf-local (replay, batch 1), kubernetes-sigs/inference-perf (LLM-call replay with DAG), SGLang mooncake replay: LLM-only. Gap is a defensible motivation line.

## Replay / determinism
Measurements: real vLLM, temperature=0, fixed seed, fixed task order. Replay for executor-only tests: LangChain SQLiteCache or a fake ChatModel replaying recorded tool-call sequences (langchain-replay idea, reimplement). vcrpy for HTTP cassettes.

## Integration risks
1 Qwen3 tool-call parsing; 2 async ToolNode fan-out multiplies offered load (disable parallel tool calls); 3 OTel plumbing/traceparent reaching vLLM; 4 open-loop overload -> cap run duration, count unfinished; 5 GPU-idle definition; 6 DABench CC BY-NC; 7 ProcessPool pickling/warmup.
