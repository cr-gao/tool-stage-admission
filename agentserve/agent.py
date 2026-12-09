import json
import time
from contextvars import ContextVar

import httpx
from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware
from langchain_core.tools import tool

from agentserve.workloads import Task, is_correct, system_prompt

_REQUEST_ID: ContextVar[str] = ContextVar("request_id")
_TOOL_RECORDS: ContextVar[list] = ContextVar("tool_records")
_LLM_SECONDS: ContextVar[list] = ContextVar("llm_seconds")
_LLM_SPANS: ContextVar[list] = ContextVar("llm_spans")


class _ModelTimer(AgentMiddleware):
    async def awrap_model_call(self, request, handler):
        t = time.monotonic()
        error = None
        try:
            return await handler(request)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"[:500]
            raise
        finally:
            end = time.monotonic()
            _LLM_SECONDS.get().append(end - t)
            _LLM_SPANS.get().append({"start_mono_s": t, "end_mono_s": end, "error": error})


def build_agent(model, family: str, fixture: str, executor: httpx.AsyncClient):
    async def call_executor(tool_name: str, args: dict) -> str:
        payload = {"request_id": _REQUEST_ID.get(), "tool": tool_name, "args": args}
        r = await executor.post("/run", json=payload)
        r.raise_for_status()
        rec = r.json()
        _TOOL_RECORDS.get().append(rec)
        return json.dumps(rec["result"])

    @tool
    async def sql_query(query: str) -> str:
        """Run a read-only SQL query against the SQLite database. Returns columns and up to 50 rows as JSON."""
        return await call_executor("sql_query", {"db_path": fixture, "query": query})

    @tool
    async def run_python(code: str) -> str:
        """Run pandas code with the DataFrame df preloaded. Returns stdout and the value of the last line as JSON."""
        return await call_executor("run_python", {"csv_path": fixture, "code": code})

    tools = [sql_query] if family == "lookup" else [run_python]
    return create_agent(model, tools=tools, system_prompt=system_prompt(family), middleware=[_ModelTimer()])


async def run_task(agent, task: Task, request_id: str, max_steps: int = 8) -> dict:
    _REQUEST_ID.set(request_id)
    _TOOL_RECORDS.set([])
    _LLM_SECONDS.set([])
    _LLM_SPANS.set([])
    t0 = time.time()
    answer_text, error = "", None
    try:
        out = await agent.ainvoke(
            {"messages": [("user", task.prompt)]},
            config={"recursion_limit": 2 * max_steps + 1},
        )
        answer_text = out["messages"][-1].content or ""
    except Exception as e:
        error = f"{type(e).__name__}: {e}"[:500]
    t1 = time.time()
    tools = _TOOL_RECORDS.get()
    llm = _LLM_SECONDS.get()
    return {
        "request_id": request_id,
        "task_id": task.id,
        "family": task.family,
        "t_start": t0,
        "t_end": t1,
        "latency_s": t1 - t0,
        "n_llm_calls": len(llm),
        "llm_s": sum(llm),
        "n_tool_calls": len(tools),
        "tool_queue_s": sum(r["t_start"] - r["t_enqueue"] for r in tools),
        "tool_exec_s": sum(r["t_end"] - r["t_start"] for r in tools),
        "answer_text": answer_text[-300:],
        "correct": is_correct(task.answer, answer_text),
        "error": error,
        "tool_records": tools,
        "llm_spans": _LLM_SPANS.get(),
    }
