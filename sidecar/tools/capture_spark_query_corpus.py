"""Capture Spark 3.5's answers to a seeded corpus of whole queries for tests/test_spark_query_corpus.py (WR-922).

tools/capture_spark_differential.py checks scalar expressions; this one checks whole queries over a small table,
the shapes the WR-171 DuckDB 1.5.6 vs 2.0 differential found most of its gaps in: window functions (ranking,
aggregate, value, ROWS and RANGE frames, named windows), GROUP BY aggregates, casts and decimal arithmetic, and
ORDER BY with NULLS FIRST/LAST, LIMIT and OFFSET. Each case runs with ANSI mode off, as a Fabric notebook's
spark.sql does, or (about one in four) on, as the Databricks SQL path does.

Needs PySpark 3.5 and Java, and is run by hand, never in CI (as tools/capture_spark_differential.py is):

    python -m venv spark && spark/bin/pip install pyspark==3.5.3
    spark/bin/python tools/capture_spark_query_corpus.py [--seed 171] [--count 3000] [--keep 160]

Every query is self-contained (its rows are a VALUES list, DATA) and ordered by a unique key, so its rows are
deterministic; window functions whose answer would depend on how ties are broken get the id as their last ORDER
BY key. The capture drops what still can't be compared: aggregates that pick any one of tied rows (mode, max_by,
min_by, first) or keep an order Spark doesn't promise (collect_list or collect_set outside sort_array or
array_sort), and queries Spark itself can't read. Then it keeps --keep of the rest, spread over the query shapes,
ANSI on and off, and answers and errors, so the test stays quick.
"""

from __future__ import annotations

import argparse
import collections
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_spark_differential import encode  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "spark_3_5_3_query_corpus.json"

DATA = """VALUES
 (1, 'a', 3, CAST(1.25 AS DECIMAL(10,2)), '1', 1.5D),
 (2, 'a', 1, CAST(-0.50 AS DECIMAL(10,2)), '2', -0.0D),
 (3, 'a', NULL, NULL, '10', NULL),
 (4, 'b', 1, CAST(99999999.99 AS DECIMAL(10,2)), ' 3', 1e20D),
 (5, 'b', 2, CAST(0.00 AS DECIMAL(10,2)), NULL, 2.5D),
 (6, NULL, 2, CAST(3.33 AS DECIMAL(10,2)), 'x', CAST('NaN' AS DOUBLE)),
 (7, NULL, NULL, CAST(-7.10 AS DECIMAL(10,2)), '-4', -1.0D),
 (8, 'c', 3, CAST(0.01 AS DECIMAL(10,2)), '2.5', 0.1D),
 (9, 'a', 1, CAST(1.25 AS DECIMAL(10,2)), '1e2', 3.0D),
 (10, 'b', NULL, CAST(-0.01 AS DECIMAL(10,2)), '', -2.5D)
 AS t(id, p, g, d, s, f)"""

NUM = ["g", "d", "f", "CAST(s AS INT)", "CAST(s AS DECIMAL(6,2))", "CAST(d AS DOUBLE)", "g * d", "d / 3",
       "CAST(f AS DECIMAL(12,3))", "CAST(s AS DOUBLE)"]
KEYS = ["g", "d", "f", "p", "s", "CAST(s AS INT)", "CAST(d AS STRING)", "g % 2", "CAST(f AS DECIMAL(12,3))"]
PARTS = ["p", "g % 2", "CAST(s AS INT) % 2", "p, g", "d > 0", "CAST(s AS INT) IS NULL"]
RANK = ["row_number()", "rank()", "dense_rank()", "percent_rank()", "cume_dist()", "ntile(3)"]
AGG = ["sum({x})", "avg({x})", "count({x})", "min({x})", "max({x})", "count(*)"]
VALUE = ["lag({x})", "lead({x}, 2)", "lag({x}, 1, 0)", "first_value({x})", "last_value({x})",
         "first_value({x}) IGNORE NULLS", "last_value({x}) IGNORE NULLS", "nth_value({x}, 2)"]
EXPR = ["CAST(d AS STRING)", "CAST(f AS STRING)", "d * d", "d / 3", "d / 0", "d % 0.3", "round(d, 1)", "bround(d, 1)",
        "CAST(f AS DECIMAL(10,3))", "CAST(s AS DECIMAL(5,1))", "CAST(s AS INT)", "CAST(s AS BIGINT) + 1",
        "CAST(s AS DOUBLE)", "d + CAST(s AS INT)", "concat(d, s)", "concat(d, '|', f)", "CAST(CAST(d AS DOUBLE) AS DECIMAL(12,4))",
        "try_cast(s AS DECIMAL(3,1))", "CAST(d AS DECIMAL(4,1))", "CAST(d AS INT)", "floor(d)", "ceil(d * 10)",
        "abs(d)", "-d", "d / g", "g / 2", "g div 2", "CAST(g AS DECIMAL(3,1)) / 7", "f / 0", "CAST(f AS INT)",
        "CAST(f AS BIGINT)", "CAST(d AS BOOLEAN)", "CAST(s AS BOOLEAN)", "CAST(f AS STRING) || s",
        "greatest(d, f)", "least(g, d)", "coalesce(d, g, f)", "nullif(g, 1) * d", "CASE WHEN d > 0 THEN d ELSE f END",
        "d = CAST(s AS DECIMAL(5,2))", "s < '2'", "f = f", "f > 1e19", "CAST(s AS DATE)", "isnan(f)",
        "format_number(d, 1)", "CAST(d * 1000000 AS DECIMAL(38,10))", "d * 1e-3", "power(d, 2)", "sqrt(d)"]
GROUPED = ["sum(d)", "avg(d)", "sum(f)", "avg(f)", "max(f)", "min(s)", "count(DISTINCT g)", "sum(CAST(s AS INT))",
           "avg(CAST(s AS DECIMAL(5,1)))", "stddev(d)", "variance(g)", "max_by(id, d)", "min_by(id, f)",
           "first(d)", "sum(DISTINCT d)", "percentile_approx(d, 0.5)", "median(d)", "collect_list(g)",
           "sort_array(collect_list(d))", "sort_array(collect_set(s), false)", "array_sort(collect_list(f))",
           "count_if(d > 0)", "bool_and(d > 0)", "sum(d) / count(*)", "mode(g)"]


def order(r: random.Random, keys: list[str], tiebreak: bool) -> str:
    out = []
    for key in r.sample(keys, r.randint(1, 2)):
        out.append(key + r.choice(["", " ASC", " DESC"]) + r.choice(["", "", " NULLS FIRST", " NULLS LAST"]))
    if tiebreak:
        out.append("id")
    return ", ".join(out)


def window(r: random.Random) -> tuple[str, str]:
    kind = r.choice(["rank", "agg", "value"])
    x = r.choice(NUM)
    part = f"PARTITION BY {r.choice(PARTS)} " if r.random() < 0.7 else ""
    frame = ""
    if kind == "rank":
        func = r.choice(RANK)
        spec = part + "ORDER BY " + order(r, KEYS, tiebreak=func in ("row_number()", "ntile(3)"))
    else:
        func = r.choice(AGG if kind == "agg" else VALUE).format(x=x)
        if kind == "agg" and r.random() < 0.35:  # RANGE over one numeric key: peers are summed as a whole
            key = r.choice(["g", "d", "f", "CAST(s AS INT)"])
            spec = part + f"ORDER BY {key}{r.choice(['', ' DESC'])}{r.choice(['', ' NULLS FIRST', ' NULLS LAST'])}"
            frame = " " + r.choice(["RANGE BETWEEN 1 PRECEDING AND CURRENT ROW", "RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW",
                                    "RANGE BETWEEN CURRENT ROW AND 2 FOLLOWING", "RANGE BETWEEN 0.5 PRECEDING AND 0.5 FOLLOWING"])
        else:
            spec = part + "ORDER BY " + order(r, KEYS, tiebreak=True) if (kind == "value" or r.random() < 0.8) else part.strip()
            if spec and "ORDER BY" in spec and r.random() < 0.6:
                frame = " " + r.choice(["ROWS BETWEEN 1 PRECEDING AND CURRENT ROW", "ROWS BETWEEN UNBOUNDED PRECEDING AND 1 FOLLOWING",
                                        "ROWS BETWEEN 2 PRECEDING AND 1 PRECEDING", "ROWS BETWEEN CURRENT ROW AND UNBOUNDED FOLLOWING",
                                        "ROWS UNBOUNDED PRECEDING"])
    return func, spec + frame


def query(r: random.Random) -> str:
    """One query: window functions, named windows, a chain of named windows, expressions, a GROUP BY or an
    ORDER BY ... LIMIT, each over DATA and ordered by its unique id (or its unique GROUP BY key)."""
    shape = r.choices(["window", "named", "chain", "expr", "group", "order"], [30, 10, 8, 25, 15, 12])[0]
    if shape == "window":
        funcs = [window(r) for _ in range(r.randint(1, 3))]
        cols = ", ".join(f"{f} OVER ({s}) AS c{i}" for i, (f, s) in enumerate(funcs))
        return f"SELECT id, {cols} FROM {DATA} ORDER BY id"
    if shape in ("named", "chain"):
        func, spec = window(r)
        if shape == "named" or "PARTITION BY" not in spec or "ORDER BY" not in spec:
            return f"SELECT id, {func} OVER w AS c0 FROM {DATA} WINDOW w AS ({spec}) ORDER BY id"
        part, rest = spec.split(" ORDER BY ", 1)
        order_part, _, frame = rest.partition(" ROWS ") if " ROWS " in rest else rest.partition(" RANGE ")
        frame_kw = "ROWS" if " ROWS " in rest else "RANGE"
        if frame:
            third = r.choice(["w3 AS (w2 {kw} {fr})", None])
            defs = f"w1 AS ({part}), w2 AS (w1 ORDER BY {order_part})"
            if third:
                defs += ", " + third.format(kw=frame_kw, fr=frame)
                use = "w3"
            else:
                use = f"(w2 {frame_kw} {frame})"
        else:
            defs, use = f"w1 AS ({part}), w2 AS (w1 ORDER BY {order_part})", "w2"
        return f"SELECT id, {func} OVER {use} AS c0 FROM {DATA} WINDOW {defs} ORDER BY id"
    if shape == "expr":
        cols = ", ".join(f"{e} AS c{i}" for i, e in enumerate(r.sample(EXPR, r.randint(1, 3))))
        return f"SELECT id, {cols} FROM {DATA} ORDER BY id"
    if shape == "group":
        key = r.choice(["p", "g", "d > 0", "CAST(s AS INT)", "f"])
        cols = ", ".join(f"{e} AS c{i}" for i, e in enumerate(r.sample(GROUPED, r.randint(1, 3))))
        return f"SELECT {key} AS k, {cols} FROM {DATA} GROUP BY {key} ORDER BY k NULLS FIRST"
    key = order(r, KEYS + ["p || s", "-f", "CAST(f AS STRING)"], tiebreak=True)
    extra = r.choice(["", " LIMIT 4", " LIMIT 3 OFFSET 2"])
    return f"SELECT id FROM {DATA} ORDER BY {key}{extra}"


# aggregates whose answer is any one of tied rows, or a list in an order Spark doesn't promise
NOT_COMPARABLE = re.compile(r"\bmode\(|\bmax_by\(|\bmin_by\(|\bfirst\(|(?<!sort_array\()(?<!array_sort\()collect_(list|set)\(")
QUOTA = {"window": 70, "group": 45, "expr": 30, "order": 15}  # cases kept per shape (of --keep 160)


def deep(value: object) -> object:
    """``encode`` for a value that may be an array (sort_array(collect_list(d)) holds decimals)."""
    return [deep(v) for v in value] if isinstance(value, list) else encode(value)


def shape(sql: str) -> str:
    if " OVER " in sql:
        return "window"
    if "GROUP BY" in sql:
        return "group"
    return "order" if sql.startswith("SELECT id FROM") else "expr"


def generate(seed: int, count: int) -> list[tuple[str, bool]]:
    """``count`` distinct (query, ANSI on) pairs."""
    r, seen = random.Random(seed), {}
    while len(seen) < count:
        q = query(r)
        seen.setdefault((q, r.random() < 0.25), None)
    return list(seen)


def keep(cases: list[dict], seed: int, total: int) -> list[dict]:
    """About ``total`` of ``cases``, spread over shape (QUOTA), ANSI (two in three off) and answer or error."""
    r, groups = random.Random(seed), collections.defaultdict(list)
    for case in cases:
        groups[(shape(case["sql"]), case["ansi"], "error" in case)].append(case)
    out = []
    for (kind, ansi, error), group in sorted(groups.items()):
        share = QUOTA[kind] * total / sum(QUOTA.values()) * (0.35 if ansi else 0.65) * (0.2 if error else 0.8)
        out += r.sample(group, min(len(group), max(1, round(share))))
    return sorted(out, key=lambda c: c["n"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=171)
    parser.add_argument("--count", type=int, default=3000)
    parser.add_argument("--keep", type=int, default=160)
    args = parser.parse_args()
    from pyspark.sql import SparkSession
    spark = (SparkSession.builder.master("local[1]").config("spark.ui.enabled", "false")
             .config("spark.sql.session.timeZone", "UTC").config("spark.sql.shuffle.partitions", "1").getOrCreate())
    spark.sparkContext.setLogLevel("OFF")
    cases = []
    for n, (sql, ansi) in enumerate(generate(args.seed, args.count), 1):
        if NOT_COMPARABLE.search(sql):
            continue
        spark.conf.set("spark.sql.ansi.enabled", str(ansi).lower())
        case: dict = {"n": n, "ansi": ansi, "sql": sql.replace(DATA, "{t}")}
        try:
            df = spark.sql(sql)
            case["rows"] = [[deep(v) for v in row] for row in df.collect()]
            case["types"] = [t for _, t in df.dtypes]
        except Exception as exc:  # noqa: BLE001 - Spark's error is the answer
            if type(exc).__name__ == "ParseException":
                continue  # a query Spark can't read (a WINDOW clause after VALUES ... AS t(...)) isn't compared
            case["error"] = f"{type(exc).__name__}: {(str(exc).strip().splitlines() or [''])[0][:200]}"
        cases.append(case)
    kept = keep(cases, 922, args.keep)
    OUT.write_text(json.dumps({"spark": spark.version, "time_zone": "UTC", "seed": args.seed, "count": args.count,
                               "data": DATA, "cases": kept}, indent=1) + "\n", encoding="utf-8")
    print(f"{len(kept)} of {len(cases)} comparable cases written to {OUT}")


if __name__ == "__main__":
    main()
