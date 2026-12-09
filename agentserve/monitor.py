import asyncio
import re
import math
import time
from pathlib import Path

import httpx

_GAUGE = re.compile(r"^vllm:num_requests_(running|waiting)(?:\{[^}\n]*\})?[ \t]+(\S+)(?:[ \t]+[^\n]*)?$", re.M)


def parse_gauges(text):
    values = {"running": [], "waiting": []}
    for name, raw in _GAUGE.findall(text):
        value = float(raw)
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"invalid {name} gauge: {raw}")
        values[name].append(value)
    if not all(values.values()):
        raise ValueError("missing running or waiting gauge")
    # Aggregate labeled engine series; this is an engine gauge, not SM utilization.
    return {name: sum(items) for name, items in values.items()}


def _cpu_stat(path: Path) -> dict:
    return {k: int(v) for k, v in (line.split() for line in Path(path).read_text().split("\n") if line)}


class Sampler:
    def __init__(self, client: httpx.AsyncClient, cpu_stat: Path, interval_s: float = 0.2):
        self.client, self.cpu_stat, self.interval_s = client, cpu_stat, interval_s
        self.samples = []

    async def _loop(self):
        while True:
            sample = {"monotonic_s": time.monotonic(), "epoch_s": time.time(),
                      "running": None, "waiting": None, "metrics_error": None}
            try:
                sample["cpu"] = _cpu_stat(self.cpu_stat)
            except (OSError, ValueError) as exc:
                sample["cpu"] = None
                sample["cpu_error"] = str(exc)
            try:
                r = await self.client.get("/metrics", timeout=2)
                r.raise_for_status()
                sample.update(parse_gauges(r.text))
            except (httpx.HTTPError, ValueError) as exc:
                sample["metrics_error"] = str(exc)
            self.samples.append(sample)
            await asyncio.sleep(self.interval_s)

    async def start(self):
        self.t0 = time.monotonic()
        self.cpu0 = _cpu_stat(self.cpu_stat)
        self.task = asyncio.create_task(self._loop())

    async def stop(self) -> dict:
        self.task.cancel()
        try:
            await self.task
        except asyncio.CancelledError:
            pass
        duration = time.monotonic() - self.t0
        cpu1 = _cpu_stat(self.cpu_stat)
        valid = [s for s in self.samples if s["metrics_error"] is None]
        running = [s["running"] for s in valid]
        waiting = [s["waiting"] for s in valid]
        return {
            "duration_s": duration,
            "n_samples": len(self.samples),
            "n_valid_samples": len(valid),
            "engine_idle_frac": sum(1 for r in running if r == 0) / len(running) if running else None,
            "mean_running": sum(running) / len(running) if running else None,
            "max_running": max(running) if running else None,
            "max_waiting": max(waiting) if waiting else None,
            "cpu_cores_used": (cpu1["usage_usec"] - self.cpu0["usage_usec"]) / 1e6 / duration,
            "nr_throttled": cpu1["nr_throttled"] - self.cpu0["nr_throttled"] if "nr_throttled" in cpu1 and "nr_throttled" in self.cpu0 else None,
        }
