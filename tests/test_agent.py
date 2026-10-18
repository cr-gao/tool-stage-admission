import sqlite3

import httpx
import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from agentserve.agent import build_agent, run_task
from agentserve.executor import ToolPool, create_app
from agentserve.tools import sql_query
from agentserve.workloads import Task


class ScriptedModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "t.db"
    con = sqlite3.connect(p)
    con.execute("create table orders(o_orderkey int, o_totalprice real)")
    con.executemany("insert into orders values(?,?)", [(1, 10.5), (2, 20.0)])
    con.commit()
    con.close()
    return str(p)


async def test_agent_runs_tool_through_executor_and_scores_answer(db):
    pool = ToolPool(k=1, k_max=1, tools={"sql_query": sql_query})
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(pool)), base_url="http://x")
    model = ScriptedModel(messages=iter([
        AIMessage(content="", tool_calls=[{"id": "c1", "name": "sql_query", "args": {"query": "select sum(o_totalprice) from orders"}}]),
        AIMessage(content="ANSWER: 30.5"),
    ]))
    agent = build_agent(model, family="lookup", fixture=db, executor=client)
    task = Task(id="t1", family="lookup", prompt="total?", answer=30.5, fixture=db)
    rec = await run_task(agent, task, request_id="r1")
    assert rec["request_id"] == "r1" and rec["task_id"] == "t1"
    assert rec["correct"] is True and rec["answer_text"] == "ANSWER: 30.5"
    assert rec["n_llm_calls"] == 2 and rec["n_tool_calls"] == 1
    assert rec["tool_exec_s"] > 0 and rec["tool_queue_s"] >= 0 and rec["llm_s"] >= 0
    assert rec["error"] is None
    pool.shutdown()
