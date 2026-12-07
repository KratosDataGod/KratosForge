"""A decimal +, - or * whose Spark precision is past 38 digits (WR-174). Spark's DecimalPrecision cuts the scale to
no fewer than 6 places (DecimalType.adjustPrecisionScale) and Spark 3.5 rounds the exact result half up to it
(Decimal.toPrecision, since SPARK-45786): NULL when it doesn't fit with ANSI off, NUMERIC_VALUE_OUT_OF_RANGE with
ANSI on. DuckDB typed two decimal(38,18) multiplied as DECIMAL(38,36) and stopped for any product of 100 or more.

Expected types are worked out from Spark's rules here; expected values are Python's exact decimal arithmetic,
rounded half up. Not run on Spark itself: UNVERIFIED there.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, localcontext

import pyarrow as pa
import pytest

from fabric_desktop import spark_decimals, sql
from fabric_desktop.engines import local_sql as ls
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from fabric_desktop.notebook import Kernel

TABLE = ("SELECT CAST('123.5' AS DECIMAL(38,18)) AS a, CAST('4.25' AS DECIMAL(38,18)) AS b, "
         "CAST('-0.0000005' AS DECIMAL(38,10)) AS h, CAST(1 AS DECIMAL(38,10)) AS one, "
         "CAST('1e37' AS DECIMAL(38,0)) AS big, CAST(7 AS BIGINT) AS n, CAST(NULL AS DECIMAL(38,18)) AS z")


def exact(value: str, scale: int) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 200
        return Decimal(value).quantize(Decimal(1).scaleb(-scale), ROUND_HALF_UP)


@pytest.fixture(scope="module")
def session():
    s = ls.DuckDBAdapter().open_session(SessionConfig("nb"))
    for dialect in ("spark", "databricks"):
        assert s.execute(CellRequest(f"CREATE OR REPLACE TABLE m_{dialect} AS {TABLE}", "sql",
                                     dialect=dialect)).status == "ok"
    yield s
    s.close()


def cell(session, expression: str, dialect: str):
    result = session.execute(CellRequest(f"SELECT {expression} AS v FROM m_{dialect}", "sql", dialect=dialect))
    if result.status == "error":
        return "error", result.outputs[-1]["evalue"]
    table = result.outputs[-1]
    return table["types"][0], table["rows"][0][0]


CASES = [  # expression, Spark's type, Spark's value
    ("a * b", "decimal(38,6)", "524.875000"),  # p 77, s 36 -> (38, 6)
    ("-a * b", "decimal(38,6)", "-524.875000"),
    ("a + b", "decimal(38,17)", "127.75000000000000000"),  # p 39, s 18 -> (38, 17)
    ("a - b", "decimal(38,17)", "119.25000000000000000"),
    ("h * one", "decimal(38,6)", "-0.000001"),  # half up, away from zero
    ("-h * one", "decimal(38,6)", "0.000001"),
    ("n * a", "decimal(38,6)", "864.500000"),  # a BIGINT counts as decimal(20,0): p 59, s 18 -> (38, 6)
    ("big + big", "decimal(38,0)", "20000000000000000000000000000000000000"),
    ("z * a", "decimal(38,6)", None),
]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize(("expression", "kind", "value"), CASES)
def test_sparks_type_and_exact_value(session, dialect, expression, kind, value):
    assert cell(session, expression, dialect) == (kind, value)


@pytest.mark.parametrize(("expression", "shown", "scale"), [
    ("big * big", "1" + "0" * 74, 0),
    ("big * 10.5", "105" + "0" * 36 + ".0", 1),
    ("a + big", "10000000000000000000000000000000000123.500000", 6),
])
def test_databricks_sql_stops_past_the_type(session, expression, shown, scale):
    kind, message = cell(session, expression, "databricks")
    assert kind == "error"
    assert (f"[NUMERIC_VALUE_OUT_OF_RANGE] {shown} cannot be represented as Decimal(38, {scale}). If necessary "
            "set ansi_mode to \"false\" to bypass this error, and return NULL instead.") in message


@pytest.mark.parametrize(("expression", "kind"), [("big * big", "decimal(38,0)"), ("big * 10.5", "decimal(38,1)"),
                                                  ("a + big", "decimal(38,6)")])  # p 57 -> (38, 6): 38 whole digits
def test_spark_sql_gives_null_past_the_type(session, expression, kind):
    assert cell(session, expression, "spark") == (kind, None)


def test_a_notebooks_spark_sql_and_dataframe_api():
    ns = Kernel().namespace
    spark = ns["spark"]
    spark.sql(f"CREATE OR REPLACE TEMP VIEW m AS {TABLE}")
    df = spark.sql("SELECT a * b AS p, a + b AS s FROM m")
    assert df.dtypes == [("p", "decimal(38,6)"), ("s", "decimal(38,17)")]
    assert df.collect()[0] == (Decimal("524.875000"), Decimal("127.75000000000000000"))
    from pyspark.sql import functions as F  # noqa: N812 - Spark's own spelling
    frame = spark.table("m").select((F.col("a") * F.col("b")).alias("p"))
    assert frame.dtypes == [("p", "decimal(38,6)")]
    assert frame.collect()[0][0] == Decimal("524.875000")


def test_sql_run():
    rows = sql.run("SELECT CAST('123.5' AS DECIMAL(38,18)) * CAST('4.25' AS DECIMAL(38,18)) AS p").to_pylist()
    assert rows == [{"p": Decimal("524.875000")}]


def test_the_function_rounds_half_up_and_marks_what_doesnt_fit():
    out = spark_decimals._decimal_op(pa.array(["0.5", "-2.5", None, "9" * 38]), pa.array(["1", "1", "1", "10"]),
                                     pa.array(["*", "*", "+", "*"]), pa.array([0, 0, 0, 0])).to_pylist()
    assert out == ["1", "-3", None, "!" + "9" * 38 + "0"]
    assert spark_decimals._decimal_op(pa.array(["1.005"]), pa.array(["0"]), pa.array(["-"]),
                                      pa.array([2])).to_pylist() == ["1.01"]
    assert exact("1.005", 2) == Decimal("1.01")


# ---- both ways of working it out: natively when DuckDB can hold the exact result, else __kf_decimal_op

def spark_type(op: str, p1: int, s1: int, p2: int, s2: int) -> tuple[int, int]:
    if op == "*":
        p, s = p1 + p2 + 1, s1 + s2
    else:
        s = max(s1, s2)
        p = max(p1 - s1, p2 - s2) + s + 1
    if p <= 38:
        return p, s
    return 38, max(38 - (p - s), min(s, 6))


@pytest.mark.parametrize(("left", "right", "op", "want"), [
    ("0.000000000100000000", "3", "*", "0.000000"),  # more than 9 places: worked out by the function
    ("0.000000500000000001", "1", "*", "0.000001"),  # half up through the function
    ("-0.000000500000000001", "1", "*", "-0.000001"),
    ("0.000000500000000000", "1", "*", "0.000001"),  # half up natively (no digits past 9 places)
    ("-0.000000500000000000", "1", "*", "-0.000001"),
    ("99999999999999999999.000000000000000000", "1", "*", "99999999999999999999.000000"),  # past the native room
])
def test_both_ways_round_half_up(left, right, op, want):
    query = f"SELECT CAST('{left}' AS DECIMAL(38,18)) {op} CAST('{right}' AS DECIMAL(38,18)) AS v"
    assert sql.run(query).to_pylist() == [{"v": Decimal(want)}]


def test_random_sums_differences_and_products_match_exact_arithmetic(session):
    import random
    rng = random.Random(174)
    con_rows = []
    for _ in range(300):
        p1, p2 = rng.randint(20, 38), rng.randint(20, 38)
        s1, s2 = rng.randint(0, min(p1, 20)), rng.randint(0, min(p2, 20))
        op = rng.choice("*+-")

        def value(p: int, s: int) -> Decimal:
            whole = rng.randint(0, min(p - s, rng.choice([2, 6, 12, p - s])))
            places = rng.randint(0, s) if rng.random() < 0.7 else s
            digits = "".join(rng.choice("0123456789") for _ in range(whole)) or "0"
            fraction = "".join(rng.choice("0123456789") for _ in range(places))
            sign = rng.choice(["", "-"])
            return Decimal(f"{sign}{digits}.{fraction}" if fraction else f"{sign}{digits}")
        x, y = value(p1, s1), value(p2, s2)
        con_rows.append((op, x, y, p1, s1, p2, s2))
    columns, values, wanted = [], [], {}
    for i, (op, x, y, p1, s1, p2, s2) in enumerate(con_rows):
        p, s = spark_type(op, p1, s1, p2, s2)
        values += [f"CAST('{x}' AS DECIMAL({p1},{s1})) AS x{i}", f"CAST('{y}' AS DECIMAL({p2},{s2})) AS y{i}"]
        columns.append(f"x{i} {op} y{i} AS v{i}")
        with localcontext() as ctx:
            ctx.prec = 200
            true = (x * y if op == "*" else x + y if op == "+" else x - y)
        want = exact(str(true), s)
        wanted[f"v{i}"] = want if abs(want) < Decimal(10) ** (p - s) else None
    # the operands as a DuckDB table, so the Spark SQL below reads typed columns
    result = session.execute(CellRequest(f"CREATE OR REPLACE TABLE r AS SELECT {', '.join(values)}", "sql",
                                         dialect="duckdb"))
    assert result.status == "ok", result.outputs
    got: dict = {}
    for start in range(0, len(columns), 50):
        result = session.execute(CellRequest(f"SELECT {', '.join(columns[start:start + 50])} FROM r", "sql",
                                             dialect="spark"))
        table = result.outputs[-1]
        got.update((k, None if v is None else Decimal(v)) for k, v in zip(table["columns"], table["rows"][0], strict=True))
    assert {k: got[k] for k in wanted if got[k] != wanted[k]} == {}
    assert sum(v is None for v in wanted.values()) < 60  # most fit, so both ways of working it out are used
