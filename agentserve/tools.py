import contextlib
import io
import sqlite3

import pandas as pd

MAX_ROWS = 50
MAX_CHARS = 2000


def sql_query(db_path: str, query: str) -> dict:
    con = sqlite3.connect(db_path)
    try:
        cur = con.execute(query)
        rows = cur.fetchmany(MAX_ROWS)
        return {"columns": [d[0] for d in cur.description], "rows": [list(r) for r in rows]}
    except sqlite3.Error as e:
        return {"error": str(e)}
    finally:
        con.close()


def run_python(csv_path: str, code: str) -> dict:
    df = pd.read_csv(csv_path)
    env = {"df": df, "pd": pd}
    lines = code.strip().split("\n")
    body, last = "\n".join(lines[:-1]), lines[-1]
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            if body:
                exec(body, env)
            try:
                value = eval(last, env)
            except SyntaxError:
                exec(last, env)
                value = None
    except Exception as e:
        return {"stdout": out.getvalue()[-MAX_CHARS:], "error": f"{type(e).__name__}: {e}"}
    return {"stdout": out.getvalue()[-MAX_CHARS:], "value": None if value is None else str(value)[:MAX_CHARS]}
