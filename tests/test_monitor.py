import asyncio

import httpx
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

from agentserve.monitor import Sampler

METRICS = 'vllm:num_requests_running{{model_name="m"}} {running}\nvllm:num_requests_waiting{{model_name="m"}} {waiting}\n'


async def test_sampler_reports_engine_idle_fraction_and_cpu_usage(tmp_path):
    state = {"running": 0, "waiting": 0}
    app = FastAPI()

    @app.get("/metrics")
    async def metrics():
        return PlainTextResponse(METRICS.format(**state))

    cpu_stat = tmp_path / "cpu.stat"
    cpu_stat.write_text("usage_usec 1000000\nuser_usec 0\nsystem_usec 0\nnr_throttled 3\n")
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://x")
    sampler = Sampler(client, cpu_stat, interval_s=0.02)
    await sampler.start()
    await asyncio.sleep(0.1)
    state.update(running=4, waiting=2)
    await asyncio.sleep(0.1)
    cpu_stat.write_text("usage_usec 3000000\nuser_usec 0\nsystem_usec 0\nnr_throttled 5\n")
    s = await sampler.stop()
    assert 0.3 < s["engine_idle_frac"] < 0.7
    assert 1.0 < s["mean_running"] < 3.0 and s["max_running"] == 4 and s["max_waiting"] == 2
    assert abs(s["cpu_cores_used"] - 2.0 / s["duration_s"]) < 1e-6
    assert s["nr_throttled"] == 2
    assert s["n_samples"] >= 5
