import asyncio
import re
import time
from pathlib import Path

import httpx

_GAUGE = re.compile(r"^vllm:num_requests_(running|waiting)\{[^}]*\} ([0-9.]+)$", re.M)


def _cpu_stat(path: Path) -> dict:
    return {k: int(v) for k, v in (line.split() for line in Path(path).read_text().split("\n") if line)}


class Sampler:
    def __init__(self, client: httpx.AsyncClient, cpu_stat: Path, interval_s: float = 0.2):
        self.client, self.cpu_stat, self.interval_s = client, cpu_stat, interval_s
        self.samples = []

    async def _loop(self):
        while True:
            r = await self.client.get("/metrics")
            g = {k: float(v) for k, v in _GAUGE.findall(r.text)}
            self.samples.append((g.get("running", 0.0), g.get("waiting", 0.0)))
            await asyncio.sleep(self.interval_s)

    async def start(self):
        self.t0 = time.time()
        self.cpu0 = _cpu_stat(self.cpu_stat)
        self.task = asyncio.create_task(self._loop())

    async def stop(self) -> dict:
        self.task.cancel()
        try:
            await self.task
        except asyncio.CancelledError:
            pass
        duration = time.time() - self.t0
        cpu1 = _cpu_stat(self.cpu_stat)
        running = [s[0] for s in self.samples]
        waiting = [s[1] for s in self.samples]
        return {
            "duration_s": duration,
            "n_samples": len(self.samples),
            "engine_idle_frac": sum(1 for r in running if r == 0) / len(running),
            "mean_running": sum(running) / len(running),
            "max_running": max(running),
            "max_waiting": max(waiting),
            "cpu_cores_used": (cpu1["usage_usec"] - self.cpu0["usage_usec"]) / 1e6 / duration,
            "nr_throttled": cpu1.get("nr_throttled", 0) - self.cpu0.get("nr_throttled", 0),
        }
