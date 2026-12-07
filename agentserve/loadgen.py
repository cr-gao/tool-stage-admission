import asyncio
import random
import time
import uuid

import numpy as np


def arrival_times(rate: float, n: int, seed: int) -> list:
    if rate == float("inf"):
        return [0.0] * n
    rng = random.Random(seed)
    t, out = 0.0, []
    for _ in range(n):
        out.append(t)
        t += rng.expovariate(rate)
    return out


async def run_open_loop(tasks, rate: float, n_requests: int, n_cap: int, run_fn, seed: int) -> list:
    sem = asyncio.Semaphore(n_cap)
    t0 = time.time()
    mono0 = time.monotonic()
    schedule = arrival_times(rate, n_requests, seed)

    async def one(i: int):
        scheduled = mono0 + schedule[i]
        await asyncio.sleep(max(0.0, scheduled - time.monotonic()))
        wake = time.monotonic()
        t_arrival = time.time()
        async with sem:
            admit_mono = time.monotonic()
            t_admit = time.time()
            rec = await run_fn(tasks[i % len(tasks)], f"{seed}-{i}-{uuid.uuid4().hex[:6]}")
        end_mono = time.monotonic()
        # Retain legacy latency for historical comparison; expose scheduled latency explicitly.
        rec.update(t_arrival=t_arrival, t_admit=t_admit, latency_s=rec["t_end"] - t_arrival,
                   t_scheduled=t0 + schedule[i], scheduled_mono_s=scheduled,
                   wake_mono_s=wake, admit_mono_s=admit_mono, end_mono_s=end_mono,
                   generator_lag_s=wake - scheduled, scheduled_latency_s=end_mono - scheduled)
        return rec

    return list(await asyncio.gather(*[one(i) for i in range(n_requests)]))


def summarize(recs: list, slo_s: float) -> dict:
    lat = np.array([r["latency_s"] for r in recs])
    ok = [r for r in recs if r["correct"] and r["error"] is None]
    span = max(r["t_end"] for r in recs) - min(r["t_arrival"] for r in recs)
    llm = sum(r["llm_s"] for r in recs)
    tool = sum(r["tool_exec_s"] for r in recs)
    return {
        "n": len(recs),
        "n_correct": sum(1 for r in recs if r["correct"]),
        "n_error": sum(1 for r in recs if r["error"] is not None),
        "p50_s": float(np.percentile(lat, 50)),
        "p95_s": float(np.percentile(lat, 95)),
        "mean_s": float(lat.mean()),
        "goodput_rps": sum(1 for r in ok if r["latency_s"] <= slo_s) / span,
        "throughput_rps": len(recs) / span,
        "tool_fraction": tool / (llm + tool) if llm + tool else 0.0,
        "mean_tool_queue_s": float(np.mean([r["tool_queue_s"] for r in recs])),
    }
