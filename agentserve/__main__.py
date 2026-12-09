import argparse
import asyncio
import json
import time
from dataclasses import asdict
from pathlib import Path

import httpx
import pandas as pd
import uvicorn
from langchain_openai import ChatOpenAI

from agentserve import tools, workloads
from agentserve.agent import build_agent, run_task
from agentserve.executor import ToolPool, create_app
from agentserve.loadgen import run_open_loop, summarize
from agentserve.monitor import Sampler


def cmd_fixtures(a):
    workloads.build_fixtures(Path(a.root))


def cmd_executor(a):
    pool = ToolPool(k=a.k, k_max=a.k_max, tools={"sql_query": tools.sql_query, "run_python": tools.run_python})
    uvicorn.run(create_app(pool), host="127.0.0.1", port=a.port, log_level="warning")


async def _run(a):
    tasks = workloads.make_tasks(Path(a.root), a.family, a.scale, a.n_tasks, a.seed)
    executor = httpx.AsyncClient(base_url=a.executor_url, timeout=600)
    (await executor.post("/admin/k", json={"k": a.k})).raise_for_status()
    model = ChatOpenAI(base_url=a.model_url, api_key="x", model=a.model, temperature=0, seed=0, max_tokens=512, timeout=600, max_retries=0)
    agent = build_agent(model, a.family, tasks[0].fixture, executor)
    metrics_client = httpx.AsyncClient(base_url=a.model_url.removesuffix("/v1"))
    sampler = Sampler(metrics_client, Path(a.cpu_stat))
    await sampler.start()
    t0 = time.time()
    recs = await run_open_loop(tasks, a.rate, a.n_requests, a.n_cap, lambda t, rid: run_task(agent, t, rid), a.seed)
    wall = time.time() - t0
    monitor = await sampler.stop()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "requests.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    (out / "samples.jsonl").write_text("".join(json.dumps(r) + "\n" for r in sampler.samples))
    (out / "tasks.json").write_text(json.dumps([asdict(t) for t in tasks], indent=2))
    pd.DataFrame([{k: v for k, v in r.items() if k not in ("tool_records", "llm_spans")} for r in recs]).to_csv(out / "requests.csv", index=False)
    summary = summarize(recs, a.slo)
    manifest = {**vars(a), "schema_version": 2, "wall_s": wall, "executor_stats": (await executor.get("/stats")).json(), "summary": summary, "monitor": monitor,
                "timing_note": "legacy latency_s starts at coroutine wake; scheduled_latency_s includes generator lag; monotonic spans available in requests.jsonl"}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str))
    print(json.dumps({**summary, **monitor}, indent=2))
    await executor.aclose()
    await metrics_client.aclose()


def cmd_run(a):
    asyncio.run(_run(a))


def cmd_figures(a):
    from agentserve import analysis

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    df = analysis.collect_runs(Path(a.runs))
    df.to_csv(out / "summary.csv", index=False)
    cols = ["run", "k", "n_cap", "n", "n_correct", "n_error", "p50_s", "p95_s", "goodput_rps", "tool_fraction", "mean_tool_queue_s", "mean_tool_exec_s", "mean_llm_s", "engine_idle_frac", "cpu_cores_used", "nr_throttled"]
    print(df[[c for c in cols if c in df.columns]].to_string())
    if df.k.nunique() > 1 and df.n_cap.nunique() == 1:
        analysis.plot_latency_vs_k(df, out / "latency_vs_k.png")
    if df.k.nunique() > 1 and df.n_cap.nunique() > 1:
        analysis.plot_grid(df, out / "grid.png")
    for m in sorted(Path(a.runs).glob("*/requests.csv")):
        analysis.plot_timeline(m, out / f"timeline_{m.parent.name}.png")


def main():
    p = argparse.ArgumentParser(prog="agentserve")
    sub = p.add_subparsers(required=True)

    f = sub.add_parser("fixtures")
    f.add_argument("--root", required=True)
    f.set_defaults(fn=cmd_fixtures)

    e = sub.add_parser("executor")
    e.add_argument("--k", type=int, required=True)
    e.add_argument("--k-max", type=int, default=32)
    e.add_argument("--port", type=int, default=8100)
    e.set_defaults(fn=cmd_executor)

    r = sub.add_parser("run")
    r.add_argument("--root", required=True)
    r.add_argument("--family", choices=["lookup", "analysis"], required=True)
    r.add_argument("--scale", default=None)
    r.add_argument("--n-tasks", type=int, default=10)
    r.add_argument("--n-requests", type=int, required=True)
    r.add_argument("--rate", type=float, required=True)
    r.add_argument("--n-cap", type=int, required=True)
    r.add_argument("--k", type=int, required=True)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--slo", type=float, default=10.0)
    r.add_argument("--executor-url", default="http://127.0.0.1:8100")
    r.add_argument("--model-url", default="http://127.0.0.1:8000/v1")
    r.add_argument("--model", default="qwen3-8b")
    r.add_argument("--cpu-stat", default="/sys/fs/cgroup/cpu.stat")
    r.add_argument("--out", required=True)
    r.set_defaults(fn=cmd_run)

    g = sub.add_parser("figures")
    g.add_argument("--runs", required=True)
    g.add_argument("--out", required=True)
    g.set_defaults(fn=cmd_figures)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
