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
    return fn(**args)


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
        async with self.limiter:
            t_start = time.time()
            result = await asyncio.get_running_loop().run_in_executor(self.pool, _call, fn, args)
            t_end = time.time()
        return {"result": result, "t_enqueue": t_enqueue, "t_start": t_start, "t_end": t_end, "k": self.k}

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
