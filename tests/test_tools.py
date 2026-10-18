import sqlite3

from agentserve.tools import run_python, sql_query


def test_sql_query_returns_rows(tmp_path):
    db = tmp_path / "t.db"
    con = sqlite3.connect(db)
    con.execute("create table orders(o_orderkey int, o_totalprice real)")
    con.executemany("insert into orders values(?,?)", [(1, 10.5), (2, 20.0)])
    con.commit()
    con.close()
    out = sql_query(str(db), "select sum(o_totalprice) from orders")
    assert out == {"columns": ["sum(o_totalprice)"], "rows": [[30.5]]}


def test_sql_query_error_is_returned_not_raised(tmp_path):
    db = tmp_path / "t.db"
    sqlite3.connect(db).close()
    out = sql_query(str(db), "select * from nope")
    assert out["error"].startswith("no such table")


def test_run_python_exposes_df_and_captures_output(tmp_path):
    csv = tmp_path / "d.csv"
    csv.write_text("a,b\n1,2\n3,4\n")
    out = run_python(str(csv), "print(df['a'].sum())\ndf['b'].mean()")
    assert out == {"stdout": "4\n", "value": "3.0"}


def test_run_python_error_is_returned_not_raised(tmp_path):
    csv = tmp_path / "d.csv"
    csv.write_text("a\n1\n")
    out = run_python(str(csv), "df['zzz']")
    assert "KeyError" in out["error"]
