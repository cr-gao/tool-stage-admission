import random
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

SCALES = {"small": 50_000, "medium": 500_000, "large": 5_000_000}
REGIONS = ["US", "EU", "APAC", "LATAM"]
CATEGORIES = list("ABCDEFGH")


@dataclass
class Task:
    id: str
    family: str
    prompt: str
    answer: float
    fixture: str
    reference_sql: str = ""
    reference_pandas: str = ""


def build_fixtures(root: Path, scales: dict = SCALES, sf: float = 0.01, seed: int = 0) -> None:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    db = root / "tpch.db"
    if not db.exists():
        con = duckdb.connect()
        con.execute("INSTALL tpch; LOAD tpch; INSTALL sqlite; LOAD sqlite;")
        con.execute(f"CALL dbgen(sf={sf})")
        decimals = con.execute(
            "SELECT table_name, column_name FROM information_schema.columns WHERE data_type LIKE 'DECIMAL%'"
        ).fetchall()
        for table, column in decimals:
            con.execute(f"ALTER TABLE {table} ALTER {column} TYPE DOUBLE")
        con.execute(f"ATTACH '{db}' AS out (TYPE sqlite)")
        for t in ("customer", "orders", "lineitem", "nation", "region", "part", "supplier", "partsupp"):
            con.execute(f"CREATE TABLE out.{t} AS SELECT * FROM {t}")
        con.close()
        s = sqlite3.connect(db)
        s.execute("CREATE INDEX idx_orders_cust ON orders(o_custkey)")
        s.execute("CREATE INDEX idx_lineitem_order ON lineitem(l_orderkey)")
        s.commit()
        s.close()
    rng = np.random.default_rng(seed)
    for name, n in scales.items():
        csv = root / f"events_{name}.csv"
        if csv.exists():
            continue
        n_users = max(100, n // 50)
        pd.DataFrame({
            "user_id": rng.integers(1, n_users + 1, n),
            "region": rng.choice(REGIONS, n),
            "category": rng.choice(CATEGORIES, n),
            "value": np.round(rng.lognormal(3.0, 1.0, n), 2),
            "day": rng.integers(1, 366, n),
        }).to_csv(csv, index=False)


LOOKUP_TEMPLATES = [
    ("What is the total price (o_totalprice) of the order with o_orderkey = {k}?",
     "SELECT o_totalprice FROM orders WHERE o_orderkey = {k}"),
    ("How many orders were placed by the customer with c_custkey = {c}?",
     "SELECT COUNT(*) FROM orders WHERE o_custkey = {c}"),
    ("What is the account balance (c_acctbal) of the customer with c_custkey = {c}?",
     "SELECT c_acctbal FROM customer WHERE c_custkey = {c}"),
    ("How many line items (rows in lineitem) belong to the order with o_orderkey = {k}?",
     "SELECT COUNT(*) FROM lineitem WHERE l_orderkey = {k}"),
    ("What is the sum of l_quantity over all line items of the order with o_orderkey = {k}?",
     "SELECT SUM(l_quantity) FROM lineitem WHERE l_orderkey = {k}"),
]

ANALYSIS_TEMPLATES = [
    ("What is the mean of the value column for rows with category '{cat}'? Round to 4 decimals.",
     "df[df.category == '{cat}'].value.mean()"),
    ("What is the total value (sum of the value column) for region '{reg}'? Round to 2 decimals.",
     "df[df.region == '{reg}'].value.sum()"),
    ("Which user_id has the largest total value? Report that user's total value, rounded to 2 decimals.",
     "df.groupby('user_id').value.sum().max()"),
    ("What is the 95th percentile of the value column for rows with day <= {d}? Round to 4 decimals.",
     "df[df.day <= {d}].value.quantile(0.95)"),
    ("Among categories, what is the largest per-category median of the value column, for region '{reg}'? Round to 4 decimals.",
     "df[df.region == '{reg}'].groupby('category').value.median().max()"),
]

LOOKUP_SYSTEM = (
    "You are a data analyst answering questions about a TPC-H database in SQLite. Tables: customer(c_custkey, c_name, "
    "c_acctbal, c_nationkey), orders(o_orderkey, o_custkey, o_totalprice, o_orderdate), lineitem(l_orderkey, l_linenumber, "
    "l_quantity, l_extendedprice). Use the sql_query tool. When you know the answer, reply with exactly one line: ANSWER: <number>"
)
ANALYSIS_SYSTEM = (
    "You are a data analyst. A pandas DataFrame named df is preloaded with columns user_id (int), region (str), category (str), "
    "value (float), day (int 1-365). Use the run_python tool to compute; the value of the last line is returned. "
    "When you know the answer, reply with exactly one line: ANSWER: <number>"
)


def make_tasks(root: Path, family: str, scale, n: int, seed: int) -> list:
    root = Path(root)
    rng = random.Random(seed)
    tasks = []
    if family == "lookup":
        db = str(root / "tpch.db")
        con = sqlite3.connect(db)
        keys = [r[0] for r in con.execute("SELECT o_orderkey FROM orders ORDER BY random() LIMIT ?", (n,))]
        custs = [r[0] for r in con.execute("SELECT c_custkey FROM customer ORDER BY random() LIMIT ?", (n,))]
        for i in range(n):
            prompt_t, sql_t = LOOKUP_TEMPLATES[i % len(LOOKUP_TEMPLATES)]
            prompt, sql = prompt_t.format(k=keys[i], c=custs[i]), sql_t.format(k=keys[i], c=custs[i])
            answer = float(con.execute(sql).fetchone()[0])
            tasks.append(Task(f"lookup-{seed}-{i}", family, prompt, answer, db, reference_sql=sql))
        con.close()
    elif family == "analysis":
        csv = str(root / f"events_{scale}.csv")
        df = pd.read_csv(csv)
        for i in range(n):
            prompt_t, expr_t = ANALYSIS_TEMPLATES[i % len(ANALYSIS_TEMPLATES)]
            p = {"cat": rng.choice(CATEGORIES), "reg": rng.choice(REGIONS), "d": rng.randint(30, 300)}
            prompt, expr = prompt_t.format(**p), expr_t.format(**p)
            answer = float(eval(expr, {"df": df}))
            tasks.append(Task(f"analysis-{scale}-{seed}-{i}", family, prompt, answer, csv, reference_pandas=expr))
    else:
        raise ValueError(family)
    return tasks


def system_prompt(family: str) -> str:
    return LOOKUP_SYSTEM if family == "lookup" else ANALYSIS_SYSTEM


_ANSWER = re.compile(r"ANSWER:\s*\$?(-?[\d,]*\.?\d+)")


def parse_answer(text: str):
    m = _ANSWER.search(text or "")
    return float(m.group(1).replace(",", "")) if m else None


def is_correct(answer: float, text: str, rel: float = 0.01) -> bool:
    got = parse_answer(text)
    return got is not None and abs(got - answer) <= max(rel * abs(answer), 1e-6)
