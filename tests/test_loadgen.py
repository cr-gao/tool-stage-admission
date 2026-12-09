import asyncio
import statistics
import time

from agentserve.loadgen import arrival_times, run_open_loop, summarize
from agentserve.workloads import Task


def test_arrival_times_are_poisson_like():
    t = arrival_times(rate=10.0, n=2000, seed=1)
    assert len(t) == 2000 and t[0] == 0.0 and all(b >= a for a, b in zip(t, t[1:]))
    gaps = [b - a for a, b in zip(t, t[1:])]
    assert abs(statistics.mean(gaps) - 0.1) < 0.01
    assert abs(statistics.pstdev(gaps) - 0.1) < 0.02


def make_tasks(n):
    return [Task(id=f"t{i}", family="lookup", prompt="p", answer=1.0, fixture="f") for i in range(n)]


async def slow_run(task, request_id, seconds=0.3):
    t0 = time.time()
    await asyncio.sleep(seconds)
    return {"request_id": request_id, "task_id": task.id, "t_start": t0, "t_end": time.time(), "correct": True, "error": None}


async def test_open_loop_arrivals_are_not_delayed_by_completions():
    t0 = time.time()
    recs = await run_open_loop(make_tasks(3), rate=20.0, n_requests=10, n_cap=100, run_fn=slow_run, seed=0)
    wall = time.time() - t0
    assert len(recs) == 10 and wall < 1.5
    assert all(r["t_admit"] >= r["t_arrival"] for r in recs)
    assert {r["task_id"] for r in recs} == {"t0", "t1", "t2"}
    assert len({r["request_id"] for r in recs}) == 10


def max_overlap(intervals):
    events = sorted([(s, 1) for s, _ in intervals] + [(e, -1) for _, e in intervals])
    cur = best = 0
    for _, d in events:
        cur += d
        best = max(best, cur)
    return best


async def test_global_cap_limits_in_flight_requests_and_records_admission_wait():
    async def run(task, request_id):
        return await slow_run(task, request_id, 0.2)
    recs = await run_open_loop(make_tasks(1), rate=float("inf"), n_requests=6, n_cap=2, run_fn=run, seed=0)
    assert max_overlap([(r["t_admit"], r["t_end"]) for r in recs]) <= 2
    assert max(r["t_admit"] - r["t_arrival"] for r in recs) >= 0.35
    assert all(r["latency_s"] == r["t_end"] - r["t_arrival"] for r in recs)
    assert all(r["scheduled_mono_s"] <= r["wake_mono_s"] <= r["admit_mono_s"] <= r["end_mono_s"] for r in recs)
    assert all(r["scheduled_latency_s"] >= r["generator_lag_s"] >= 0 for r in recs)


def test_summarize_reports_tail_latency_goodput_and_tool_fraction():
    recs = [
        {"t_arrival": 0.0, "t_end": 1.0, "latency_s": 1.0, "correct": True, "error": None, "llm_s": 0.6, "tool_exec_s": 0.2, "tool_queue_s": 0.1},
        {"t_arrival": 0.5, "t_end": 2.5, "latency_s": 2.0, "correct": False, "error": None, "llm_s": 1.0, "tool_exec_s": 0.5, "tool_queue_s": 0.0},
        {"t_arrival": 1.0, "t_end": 2.0, "latency_s": 1.0, "correct": True, "error": "boom", "llm_s": 0.0, "tool_exec_s": 0.0, "tool_queue_s": 0.0},
    ]
    s = summarize(recs, slo_s=1.5)
    assert s["n"] == 3 and s["n_correct"] == 2 and s["n_error"] == 1
    assert s["p50_s"] == 1.0 and s["p95_s"] == 1.9
    assert s["goodput_rps"] == 1 / 2.5
    assert s["tool_fraction"] == (0.2 + 0.5) / (0.6 + 0.2 + 1.0 + 0.5)
