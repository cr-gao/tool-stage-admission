import asyncio
import multiprocessing
import os
import time
from concurrent.futures import ProcessPoolExecutor

import anyio
from fastapi import FastAPI
from pydantic import BaseModel


def _init_worker():
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[var] = "1"


def _call(fn, args):
    from agentserve.tools import PHASES
    phases = []
    token = PHASES.set(phases)
    start, cpu = time.monotonic(), time.process_time()
    error = None
    try:
        result = fn(**args)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        result = {"error": error}
    finally:
        end, used = time.monotonic(), time.process_time() - cpu
        PHASES.reset(token)
    return {"result": result, "worker": {"pid": os.getpid(), "start_mono_s": start,
            "end_mono_s": end, "wall_s": end - start, "cpu_s": used,
            "phases": phases, "error": error}}


class ToolPool:
    def __init__(self, k: int, k_max: int, tools: dict):
        self.tools = tools
        self.limiter = anyio.CapacityLimiter(k)
        self.pool = ProcessPoolExecutor(max_workers=k_max, initializer=_init_worker, mp_context=multiprocessing.get_context("spawn"))

    @property
    def k(self) -> int:
        return int(self.limiter.total_tokens)

    def set_k(self, k: int) -> None:
        self.limiter.total_tokens = k

    def stats(self) -> dict:
        s = self.limiter.statistics()
        return {"k": self.k, "running": s.borrowed_tokens, "queued": s.tasks_waiting}

    async def run(self, tool: str, args: dict) -> dict:
        fn = self.tools[tool]
        t_enqueue = time.time()
        enqueue_mono = time.monotonic()
        async with self.limiter:
            t_start = time.time()
            start_mono = time.monotonic()
            completed = await asyncio.get_running_loop().run_in_executor(self.pool, _call, fn, args)
            end_mono = time.monotonic()
            t_end = time.time()
        return {**completed, "t_enqueue": t_enqueue, "t_start": t_start, "t_end": t_end, "k": self.k,
                "enqueue_mono_s": enqueue_mono, "start_mono_s": start_mono, "end_mono_s": end_mono,
                "dispatch_s": completed["worker"]["start_mono_s"] - start_mono,
                "return_s": end_mono - completed["worker"]["end_mono_s"]}

    def shutdown(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)


class RunRequest(BaseModel):
    request_id: str
    tool: str
    args: dict


class KRequest(BaseModel):
    k: int


def create_app(pool: ToolPool) -> FastAPI:
    app = FastAPI()

    @app.post("/run")
    async def run(req: RunRequest):
        out = await pool.run(req.tool, req.args)
        out["request_id"] = req.request_id
        out["tool"] = req.tool
        return out

    @app.post("/admin/k")
    async def set_k(req: KRequest):
        pool.set_k(req.k)
        return {"k": pool.k}

    @app.get("/stats")
    async def stats():
        return pool.stats()

    return app
