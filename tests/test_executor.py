import asyncio
import time

import httpx
import pytest

from agentserve.executor import ToolPool, create_app


def sleep_tool(seconds: float) -> float:
    time.sleep(seconds)
    return seconds


def max_overlap(intervals):
    events = sorted([(s, 1) for s, _ in intervals] + [(e, -1) for _, e in intervals])
    cur = best = 0
    for _, d in events:
        cur += d
        best = max(best, cur)
    return best


@pytest.fixture
def pool():
    p = ToolPool(k=2, k_max=4, tools={"sleep": sleep_tool})
    yield p
    p.shutdown()


async def test_execution_concurrency_never_exceeds_k(pool):
    results = await asyncio.gather(*[pool.run("sleep", {"seconds": 0.2}) for _ in range(6)])
    assert max_overlap([(r["t_start"], r["t_end"]) for r in results]) <= 2


async def test_result_reports_fifo_timing_and_k(pool):
    r = await pool.run("sleep", {"seconds": 0.05})
    assert r["result"] == 0.05
    assert r["t_enqueue"] <= r["t_start"] <= r["t_end"]
    assert r["t_end"] - r["t_start"] >= 0.05
    assert r["k"] == 2
    w = r["worker"]
    assert r["start_mono_s"] <= w["start_mono_s"] <= w["end_mono_s"] <= r["end_mono_s"]
    # Windows Python 3.10 monotonic clock can have ~16 ms resolution.
    assert w["wall_s"] >= 0.03 and 0 <= w["cpu_s"] < w["wall_s"]
    assert r["dispatch_s"] >= 0 and r["return_s"] >= 0


def failing_tool():
    raise RuntimeError("diagnostic failure")


async def test_worker_failure_retains_timing():
    p = ToolPool(k=1, k_max=1, tools={"fail": failing_tool})
    try:
        r = await p.run("fail", {})
        assert "diagnostic failure" in r["result"]["error"]
        assert r["worker"]["error"] and r["worker"]["wall_s"] >= 0
    finally:
        p.shutdown()


async def test_raising_k_allows_more_parallelism(pool):
    pool.set_k(4)
    results = await asyncio.gather(*[pool.run("sleep", {"seconds": 0.2}) for _ in range(4)])
    assert max_overlap([(r["t_start"], r["t_end"]) for r in results]) == 4
    assert all(r["k"] == 4 for r in results)


async def test_http_run_and_admin_k(pool):
    app = create_app(pool)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://x") as c:
        r = await c.post("/run", json={"request_id": "r1", "tool": "sleep", "args": {"seconds": 0.01}})
        assert r.status_code == 200
        body = r.json()
        assert body["result"] == 0.01 and body["k"] == 2 and body["request_id"] == "r1"
        r = await c.post("/admin/k", json={"k": 3})
        assert r.json() == {"k": 3}
        r = await c.get("/stats")
        assert r.json()["k"] == 3
