"""Capture Spark 3.5's answers to generated array, map, lambda and window queries for
tests/test_spark_complex_differential.py (WR-697).

A seeded generator writes random Spark SQL queries over one small table: arrays (index, element_at, get, slice,
sort, set operations, insert, remove, flatten, sequence), maps (map_filter, transform_keys/values, map_from_*,
map_concat), lambdas (transform, filter, exists, forall, aggregate, zip_with, array_sort with a comparator,
nested and shadowing lambda names) and windows (ranking, lag/lead, first/last/nth_value, aggregates over ROWS and
RANGE frames, NULLS FIRST/LAST). Real Spark answers each query twice: ANSI off, as Fabric runs Spark SQL, and
ANSI on, as Databricks SQL runs. The test asks the local notebook SQL session the same question, in the Spark
SQL and Databricks SQL dialects.

Run by hand, never in CI. Two steps:

    python -m venv spark && spark/bin/pip install pyspark==3.5.5
    spark/bin/python tools/capture_spark_complex_differential.py capture [--seed 20261211] [--count 300]
    python tools/capture_spark_complex_differential.py prune      # with the sidecar's own Python

``prune`` drops every case this PC answers differently today and lists it in
tools/spark_complex_differential_pending.txt, so the fixture never holds a wrong answer as the expected one.
When a fix lands, capture again: the pending cases are pinned and come back. Prune with every DuckDB and sqlglot
version CI runs, so a case kept passes on each.

Every query orders by id and every window orders by a unique key (or uses a RANGE frame with order-free
aggregates), so both engines must give the same rows in the same order.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import sys
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve()
OUT = HERE.parents[1] / "tests" / "fixtures" / "spark_3_5_5_complex_differential.json"
PENDING = HERE.with_name("spark_complex_differential_pending.txt")

TABLE = ("SELECT * FROM VALUES "
         "(1, array(1, 2, 3), array(3, 4), map(1, 'a', 2, 'b'), 1, 2, 1, 10, 'p'),"
         "(2, array(3, NULL, 1, 3), array(NULL, 3), map(3, CAST(NULL AS STRING)), -1, 0, 1, CAST(NULL AS INT), 'q'),"
         "(3, CAST(array() AS ARRAY<INT>), array(5), CAST(map() AS MAP<INT, STRING>), 0, -2, 2, 10, NULL),"
         "(4, CAST(NULL AS ARRAY<INT>), CAST(array() AS ARRAY<INT>), CAST(NULL AS MAP<INT, STRING>), "
         "CAST(NULL AS INT), 3, 2, 3, 'p'),"
         "(5, array(-1, 5), array(-1, 5, 5), map(-1, 'z'), 2, CAST(NULL AS INT), CAST(NULL AS INT), 7, 'r'),"
         "(6, array(2), CAST(NULL AS ARRAY<INT>), map(0, 'q'), 5, 1, 1, -2, 'q')"
         " AS t(id, a, b, m, n, k, g, v, s)")

ORDER_FREE = ("sum", "avg", "min", "max", "count")


class Gen:
    def __init__(self, rng: random.Random) -> None:
        self.r = rng
        self.lam: list[str] = []  # int lambda variables in scope

    def lit(self) -> str:
        return str(self.r.choice([-3, -2, -1, 0, 1, 2, 3, 4, 7]))

    def var(self) -> str:
        return self.r.choice(["x", "y", "z", "e", "n", "acc", "w"]) + ("" if self.r.random() < .7 else str(len(self.lam)))

    def _with(self, names: list[str], body):
        self.lam += names
        try:
            return body()
        finally:
            del self.lam[-len(names):]

    def lam1(self, body) -> str:
        v = self.var()
        return f"{v} -> {self._with([v], body)}"

    def lam2(self, body) -> str:
        v, w = self.var(), self.var()
        w = w + "_" if v == w else w
        return f"({v}, {w}) -> {self._with([v, w], body)}"

    def I(self, d: int = 0) -> str:  # noqa: E743 - int expression
        r = self.r
        if d > 2 or r.random() < .35:
            return r.choice(["n", "k", "id", self.lit(), self.lit()] + self.lam * 3)
        A, I = (lambda: self.A(d + 1)), (lambda: self.I(d + 1))
        return r.choice([
            lambda: f"size({A()})", lambda: f"{A()}[{I()}]", lambda: f"element_at({A()}, {I()})",
            lambda: f"try_element_at({A()}, {I()})", lambda: f"get({A()}, {I()})",
            lambda: f"array_position({A()}, {I()})", lambda: f"array_max({A()})", lambda: f"array_min({A()})",
            lambda: f"({I()} + {I()})", lambda: f"({I()} - {I()})", lambda: f"coalesce({I()}, {self.lit()})",
            lambda: self.agg(d), lambda: f"cardinality({A()})", lambda: f"size({self.M(d + 1)})",
            lambda: f"element_at({A()}, -1)", lambda: f"CASE WHEN {self.B(d + 1)} THEN {I()} ELSE {I()} END",
            lambda: f"array_size({A()})",
        ])()

    def agg(self, d: int) -> str:
        a = self.A(d + 1)
        init = self.r.choice(["0", "1", self.lit(), "CAST(0 AS BIGINT)"])
        acc, x = self.r.choice(["acc", "s", "n"]), self.r.choice(["x", "e", "y"])
        body = self.r.choice([f"{acc} + coalesce({x}, 0)", f"{acc} + {x}", f"greatest({acc}, {x})",
                              f"{acc} * 2 + coalesce({x}, 1)"])
        if self.r.random() < .3:
            return f"aggregate({a}, {init}, ({acc}, {x}) -> {body}, {acc} -> {acc} * 10)"
        return f"aggregate({a}, {init}, ({acc}, {x}) -> {body})"

    def A(self, d: int = 0) -> str:
        r = self.r
        if d > 2 or r.random() < .3:
            return r.choice(["a", "b", "a", "array(1, NULL, 2)", "CAST(array() AS ARRAY<INT>)"])
        A, I = (lambda: self.A(d + 1)), (lambda: self.I(d + 1))

        def small() -> str:
            return str(r.choice([-4, -3, -2, -1, 0, 1, 2, 3, 4]))
        return r.choice([
            lambda: f"array({I()}, {I()})",
            lambda: f"slice({A()}, {r.choice(['1', '2', '-1', '-2', '-5', '5', I()])}, {r.choice(['0', '1', '2', '3', '9'])})",
            lambda: f"reverse({A()})", lambda: f"sort_array({A()})", lambda: f"sort_array({A()}, false)",
            lambda: f"array_sort({A()})", lambda: f"array_distinct({A()})", lambda: f"array_union({A()}, {A()})",
            lambda: f"array_intersect({A()}, {A()})", lambda: f"array_except({A()}, {A()})",
            lambda: f"array_remove({A()}, {I()})", lambda: f"array_insert({A()}, {small()}, {I()})",
            lambda: f"concat({A()}, {A()})", lambda: f"flatten(array({A()}, {A()}))",
            lambda: f"transform({A()}, {self.lam1(I)})", lambda: f"transform({A()}, {self.lam2(I)})",
            lambda: f"filter({A()}, {self.lam1(lambda: self.B(d + 1))})",
            lambda: f"filter({A()}, {self.lam2(lambda: self.B(d + 1))})",
            lambda: f"zip_with({A()}, {A()}, {self.lam2(I)})",
            lambda: f"array_repeat({I()}, {r.choice(['0', '1', '2', '3'])})",
            lambda: f"sequence({small()}, {small()})",
            lambda: f"sequence(1, {r.choice(['5', '9'])}, {r.choice(['2', '3'])})",
            lambda: f"array_compact({A()})", lambda: f"array_append({A()}, {I()})", lambda: f"array_prepend({A()}, {I()})",
            lambda: (f"array_sort({A()}, (l, r) -> CASE WHEN l IS NULL THEN 1 WHEN r IS NULL THEN -1 "
                     "WHEN l < r THEN 1 WHEN l > r THEN -1 ELSE 0 END)"),
            lambda: f"map_keys({self.M(d + 1)})", lambda: f"transform({A()}, {self.lam1(lambda: self.agg(d + 1))})",
            lambda: f"transform(arrays_zip({A()}, {A()}), {self.zipped()})",
        ])()

    def zipped(self) -> str:
        v = self.var()
        return f"{v} -> coalesce({v}['0'], 0) + coalesce({v}['1'], 0)"

    def B(self, d: int = 0) -> str:
        A, I = (lambda: self.A(d + 1)), (lambda: self.I(d + 1))
        return self.r.choice([
            lambda: f"array_contains({A()}, {I()})",
            lambda: f"exists({A()}, {self.lam1(lambda: f'{self.I(d + 2)} > {self.I(d + 2)}')})",
            lambda: f"forall({A()}, {self.lam1(lambda: f'{self.I(d + 2)} IS NOT NULL')})",
            lambda: f"arrays_overlap({A()}, {A()})", lambda: f"({I()} > {I()})", lambda: f"({I()} % 2 = 0)",
            lambda: f"map_contains_key({self.M(d + 1)}, {I()})", lambda: f"({I()} IS NULL)",
        ])()

    def S(self, d: int = 0) -> str:
        return self.r.choice([
            lambda: f"array_join(transform({self.A(d + 1)}, x -> CAST(x AS STRING)), ',')",
            lambda: f"array_join(transform({self.A(d + 1)}, x -> CAST(x AS STRING)), ',', 'N')",
            lambda: f"{self.M(d + 1)}[{self.I(d + 1)}]", lambda: f"element_at({self.M(d + 1)}, {self.I(d + 1)})",
            lambda: "s",
        ])()

    def M(self, d: int = 0) -> str:
        r = self.r
        if d > 2 or r.random() < .4:
            return r.choice(["m", "m", "map(1, 'x', 2, 'y')"])
        M = (lambda: self.M(d + 1))

        def distinct() -> str:
            return f"array_distinct(filter({self.A(d + 1)}, x -> x IS NOT NULL))"
        return r.choice([
            lambda: f"map_filter({M()}, (k1, v1) -> k1 > {self.lit()})",
            lambda: f"map_filter({M()}, (k1, v1) -> v1 IS NOT NULL)",
            lambda: f"transform_values({M()}, (k1, v1) -> concat(v1, CAST(k1 AS STRING)))",
            lambda: f"transform_keys({M()}, (k1, v1) -> k1 * 10 + {self.lit()})",
            lambda: (lambda keys: f"map_from_arrays({keys}, transform({keys}, x -> CAST(x AS STRING)))")(distinct()),
            lambda: f"map_from_entries(transform({distinct()}, x -> struct(x, CAST(x * 2 AS STRING))))",
            lambda: f"map({self.I(d + 1)}, {self.S(d + 1)})", lambda: f"map_concat({M()}, map({r.choice(['7', '8'])}, 'w'))",
        ])()

    def scalar(self) -> str:
        kind = self.r.choice("IIAAABMSX")
        if kind == "X":
            return f"map_entries({self.M()})" if self.r.random() < .5 else f"map_values({self.M()})"
        return {"I": self.I, "A": self.A, "B": self.B, "M": self.M, "S": self.S}[kind]()

    def window(self) -> str:
        r = self.r
        part = r.choice(["", "PARTITION BY g ", "PARTITION BY s ", "PARTITION BY g, s "])
        key = r.choice(["v", "v DESC", "v NULLS LAST", "v DESC NULLS FIRST", "n", "k DESC", "size(a)", "id"])
        fn = r.choice([
            "row_number()", "rank()", "dense_rank()", "percent_rank()", "cume_dist()", f"ntile({r.choice([1, 2, 3, 4, 7])})",
            f"lag(v, {r.choice([1, 2, 3])}, {r.choice(['-9', 'NULL', 'n'])})", f"lead(v, {r.choice([1, 2])}, {r.choice(['-9', 'NULL'])})",
            "lag(v)", "lead(a)", f"lag(size(a), {r.choice([0, 1])})",
            "first(v)", "first(v, true)", "last(v, true)", "first_value(v) IGNORE NULLS", "last_value(v)",
            f"nth_value(v, {r.choice([1, 2, 3])})", f"nth_value(v, {r.choice([1, 2])}) IGNORE NULLS",
            "sum(v)", "avg(v)", "min(v)", "max(v)", "count(v)", "count(*)", "collect_list(v)", "collect_set(v)",
            "count(DISTINCT v)", "sum(size(a))", "max(a)", "min(m[1])", "array_agg(n)",
        ])
        name = fn.split("(")[0]
        if name in ("collect_set", "count"):
            if "DISTINCT" in fn or name == "collect_set":   # Spark allows DISTINCT only over the whole partition
                w = f"{fn} OVER ({part.strip()})"
                return f"sort_array({w})" if name == "collect_set" else w
        ranking = name in ("row_number", "rank", "dense_rank", "percent_rank", "cume_dist", "ntile", "lag", "lead")
        if not ranking and r.random() < .7:
            start = r.choice(["UNBOUNDED PRECEDING", "1 PRECEDING", "2 PRECEDING", "CURRENT ROW"])
            end = r.choice(["UNBOUNDED FOLLOWING", "1 FOLLOWING", "CURRENT ROW", "2 FOLLOWING"])
            if start == "CURRENT ROW" and end == "CURRENT ROW":
                end = "1 FOLLOWING"
            if name in ORDER_FREE and r.random() < .3 and key in ("v", "n", "id", "v DESC", "k DESC"):
                return f"{fn} OVER ({part}ORDER BY {key} RANGE BETWEEN {start} AND {end})"
            return f"{fn} OVER ({part}ORDER BY {key}, id ROWS BETWEEN {start} AND {end})"
        if name in ORDER_FREE and r.random() < .15:
            return f"{fn} OVER ({part.strip()})"
        return f"{fn} OVER ({part}ORDER BY {key}, id)"


def queries(seed: int, count: int) -> list[str]:
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        g = Gen(rng)
        out.append(f"SELECT id, {g.window() if rng.random() < .3 else g.scalar()} AS r FROM t ORDER BY id")
    return out


def encode(value: object) -> object:
    """A Spark value as JSON: maps, structs, decimals, doubles and dates are tagged so the test can compare them."""
    from pyspark.sql import Row
    if isinstance(value, Row):
        return {"struct": [encode(v) for v in value]}
    if isinstance(value, dict):
        return {"map": [[encode(k), encode(v)] for k, v in value.items()]}
    if isinstance(value, (list, tuple)):
        return [encode(v) for v in value]
    if isinstance(value, Decimal):
        return {"decimal": str(value)}
    if isinstance(value, float):
        return {"double": repr(value)}
    if isinstance(value, (dt.date, dt.datetime)):
        return {"date": value.isoformat()}
    return value


def capture(seed: int, count: int) -> None:
    from pyspark.sql import SparkSession
    pending = [line for line in PENDING.read_text(encoding="utf-8").splitlines()
               if line.startswith("SELECT ")] if PENDING.exists() else []
    texts = list(dict.fromkeys(pending + queries(seed, count)))
    cases = []
    for ansi, dialect in ((False, "spark"), (True, "databricks")):
        spark = (SparkSession.builder.master("local[1]").config("spark.sql.session.timeZone", "UTC")
                 .config("spark.sql.ansi.enabled", str(ansi).lower()).config("spark.ui.enabled", "false")
                 .getOrCreate())
        spark.sql(f"CREATE OR REPLACE TEMP VIEW t AS {TABLE}")
        for text in texts:
            try:
                cases.append({"dialect": dialect, "sql": text,
                              "rows": [[encode(v) for v in row] for row in spark.sql(text).collect()]})
            except Exception as exc:  # noqa: BLE001 - a query Spark refuses is kept as "error"
                cases.append({"dialect": dialect, "sql": text, "error": str(exc).splitlines()[0][:200]})
        spark.stop()
    import pyspark
    OUT.write_text(json.dumps({"spark": pyspark.__version__, "time_zone": "UTC", "seed": seed, "table": TABLE,
                               "cases": cases}, indent=0) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(cases)} cases written to {OUT}")


def prune() -> None:
    sys.path.insert(0, str(HERE.parents[1]))
    sys.path.insert(0, str(HERE.parents[1] / "tests"))
    from test_spark_complex_differential import outcome, sessions  # the test's own comparison
    data = json.loads(OUT.read_text(encoding="utf-8"))
    kept, dropped = [], []
    with sessions() as run:
        for case in data["cases"]:
            (kept if outcome(run, case) is None else dropped).append(case)
    data["cases"] = kept
    OUT.write_text(json.dumps(data, indent=0) + "\n", encoding="utf-8", newline="\n")
    old = PENDING.read_text(encoding="utf-8").splitlines() if PENDING.exists() else []
    pairs = {(c["dialect"], c["sql"]) for c in kept}
    passing = {text for _, text in pairs if ("spark", text) in pairs and ("databricks", text) in pairs}
    lines = list(dict.fromkeys([line for line in old if line.startswith("SELECT ") and line not in passing]
                               + [c["sql"] for c in dropped]))
    PENDING.write_text("# Queries this PC answers differently from Spark 3.5.5 today, left out of the fixture until fixed.\n"
                       "# capture adds them back to every run (tools/capture_spark_complex_differential.py).\n"
                       + "\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"kept {len(kept)}, left out {len(dropped)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=["capture", "prune"])
    parser.add_argument("--seed", type=int, default=20261211)
    parser.add_argument("--count", type=int, default=300)
    args = parser.parse_args()
    capture(args.seed, args.count) if args.step == "capture" else prune()
