import asyncio

import httpx
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

from agentserve.monitor import Sampler
from agentserve.monitor import parse_gauges
import pytest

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


def test_gauges_missing_invalid_and_multiple_engines():
    with pytest.raises(ValueError):
        parse_gauges('vllm:num_requests_running 0\n')
    with pytest.raises(ValueError):
        parse_gauges('vllm:num_requests_running NaN\nvllm:num_requests_waiting 0\n')
    assert parse_gauges('vllm:num_requests_running{engine="0"} 2\n'
                        'vllm:num_requests_running{engine="1"} 3\n'
                        'vllm:num_requests_waiting 1\n') == {"running": 5, "waiting": 1}


async def test_missing_metrics_do_not_become_idle(tmp_path):
    cpu = tmp_path / "cpu.stat"
    cpu.write_text("usage_usec 0\nnr_throttled 0\n")
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="")), base_url="http://x")
    sampler = Sampler(client, cpu, interval_s=0.01)
    await sampler.start()
    await asyncio.sleep(0.05)
    stats = await sampler.stop()
    assert stats["n_samples"] > 0 and stats["n_valid_samples"] == 0
    assert stats["engine_idle_frac"] is None
    assert all(s["metrics_error"] for s in sampler.samples)
    await client.aclose()
