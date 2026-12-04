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
