import sqlite3

import pandas as pd
import pytest

from agentserve.workloads import build_fixtures, is_correct, make_tasks, parse_answer


@pytest.mark.parametrize("text,value", [
    ("ANSWER: 12.5", 12.5),
    ("The result is\nANSWER: 1,234", 1234.0),
    ("ANSWER: -3", -3.0),
    ("no answer here", None),
])
def test_parse_answer(text, value):
    assert parse_answer(text) == value


def test_is_correct_uses_relative_tolerance():
    assert is_correct(1000.0, "ANSWER: 1004")
    assert not is_correct(1000.0, "ANSWER: 1020")
    assert not is_correct(1000.0, "nothing")


@pytest.fixture(scope="module")
def fixtures(tmp_path_factory):
    root = tmp_path_factory.mktemp("fx")
    build_fixtures(root, scales={"tiny": 1000})
    return root


def test_build_fixtures_creates_sqlite_and_csv(fixtures):
    con = sqlite3.connect(fixtures / "tpch.db")
    n = con.execute("select count(*) from orders").fetchone()[0]
    assert n > 1000
    assert con.execute("select count(*) from customer").fetchone()[0] > 100
    df = pd.read_csv(fixtures / "events_tiny.csv")
    assert len(df) == 1000
    assert set(df.columns) == {"user_id", "region", "category", "value", "day"}


def test_lookup_tasks_have_answers_matching_direct_query(fixtures):
    tasks = make_tasks(fixtures, family="lookup", scale=None, n=5, seed=0)
    assert len(tasks) == 5 and len({t.prompt for t in tasks}) == 5
    con = sqlite3.connect(fixtures / "tpch.db")
    for t in tasks:
        assert t.family == "lookup" and t.fixture == str(fixtures / "tpch.db")
        assert isinstance(t.answer, float)
        assert t.answer == con.execute(t.reference_sql).fetchone()[0]


def test_decimal_columns_are_stored_as_real_in_sqlite(fixtures):
    con = sqlite3.connect(fixtures / "tpch.db")
    assert con.execute("select typeof(o_totalprice) from orders limit 1").fetchone()[0] == "real"
    assert con.execute("select typeof(l_quantity) from lineitem limit 1").fetchone()[0] == "real"


def test_analysis_tasks_have_answers_matching_pandas(fixtures):
    tasks = make_tasks(fixtures, family="analysis", scale="tiny", n=5, seed=0)
    assert len(tasks) == 5
    df = pd.read_csv(fixtures / "events_tiny.csv")
    for t in tasks:
        assert t.fixture == str(fixtures / "events_tiny.csv")
        assert t.answer == pytest.approx(eval(t.reference_pandas, {"df": df}))
