"""A decimal division (and avg) whose scaled dividend needs more than 38 digits (WR-190). Spark's Divide computes the
exact quotient and rounds it half up to its result scale; this PC worked it out through DOUBLE, so all but about 16
of its digits could be wrong, silently. It is now worked out by __kf_decimal_op. Expected values are Python's exact
decimal arithmetic under Spark's DecimalPrecision rules; not run on Spark: UNVERIFIED there.
"""

from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_HALF_UP, Context, Decimal

import pyarrow as pa
import pytest

from fabric_desktop import spark_decimals, sql
from fabric_desktop.engines import local_sql as ls
from fabric_desktop.engines.contract import CellRequest, SessionConfig


def quotient(x: str, y: str, scale: int) -> Decimal:
    exact = Context(prec=200, rounding=ROUND_DOWN).divide(Decimal(x), Decimal(y))
    return exact.quantize(
        Decimal(1).scaleb(-scale), ROUND_HALF_UP, Context(prec=200))


def one(query: str):
    return sql.run(query).to_pylist()[0]["v"]


@pytest.mark.parametrize(("x", "y"), [
    ("12345678901234567890.123456789012345678", "3.000000000000000001"),  # DOUBLE gave ...748.252160
    ("-12345678901234567890.123456789012345678", "7"),
    ("1", "3"),
    ("-2", "3"),  # -0.6666665 rounds away from zero
    ("0.000001500000000000", "3"),  # 0.0000005 exactly: half up
])
def test_two_decimal_38_18_divided(x, y):
    # Spark: scale max(6, 18 + 38 + 1) -> precision 77 -> adjusted to (38, 6)
    want = quotient(x, y, 6)
    assert one(f"SELECT CAST('{x}' AS DECIMAL(38,18)) / CAST('{y}' AS DECIMAL(38,18)) AS v") == want


def test_a_zero_divisor_is_null_with_ansi_off():
    assert one("SELECT CAST('5' AS DECIMAL(38,18)) / CAST('0' AS DECIMAL(38,18)) AS v") is None


@pytest.fixture(scope="module")
def session():
    s = ls.DuckDBAdapter().open_session(SessionConfig("nb"))
    yield s
    s.close()


def cell(session, query: str, dialect: str = "spark"):
    r = session.execute(CellRequest(query, "sql", dialect=dialect))
    if r.status == "error":
        return "error", r.outputs[-1]["evalue"]
    return r.outputs[-1]["types"], r.outputs[-1]["rows"]


def test_avg_of_a_wide_decimal(session):
    # avg of decimal(38,18) is decimal(38,22). The sum, 17 whole digits, scaled by 22 places is past 38 digits.
    values = ["9999999999999999.123456789012345678", "9999999999999999.000000000000000001", "9999999999999998.5"]
    rows = ", ".join(f"(CAST('{v}' AS DECIMAL(38,18)))" for v in values)
    assert cell(session, f"CREATE OR REPLACE TABLE w AS SELECT * FROM VALUES {rows} AS t(x)", "duckdb")[0] != "error"
    total = Decimal(0)
    for v in values:
        total = Context(prec=200).add(total, Decimal(v))
    assert cell(session, "SELECT avg(x) AS v FROM w") == (["decimal(38,22)"], [[str(quotient(str(total), "3", 22))]])


def test_a_quotient_past_its_type(session):
    query = ("SELECT CAST('99999999999999999999.999999999999999999' AS DECIMAL(38,18)) / "
             "CAST('0.000000000000000001' AS DECIMAL(38,18)) AS v")
    assert cell(session, query) == (["decimal(38,6)"], [[None]])  # ANSI off: NULL
    kind, message = cell(session, query, "databricks")
    assert kind == "error" and ("[NUMERIC_VALUE_OUT_OF_RANGE] 99999999999999999999999999999999999999"
                                                  ".000000 cannot be represented as Decimal(38, 6).") in message


def test_the_databricks_cell_path(session):
    assert cell(session, "SELECT CAST('12345678901234567890.123456789012345678' AS DECIMAL(38,18)) / "
                         "CAST('3.000000000000000001' AS DECIMAL(38,18)) AS v", "databricks") == (
        ["decimal(38,6)"], [["4115226300411522628.669410"]])


def test_the_function_divides_and_cuts_before_it_rounds():
    out = spark_decimals._decimal_op(pa.array(["1", "2", "1", None]), pa.array(["3", "3", "0", "1"]),
                                     pa.array(["/"] * 4), pa.array([2, 0, 2, 2])).to_pylist()
    assert out == ["0.33", "1", None, None]


def test_a_frame_whose_connection_lacks_the_function_keeps_duckdbs_division():
    # an Academy lab's PySpark session runs on a plain DuckDB connection, which has no __kf_decimal_op (WR-190)
    import duckdb

    columns = [("x", "DECIMAL(38,18)"), ("y", "DECIMAL(38,18)")]
    plain = duckdb.connect()
    [without] = spark_decimals.spark_decimal_columns(["x / y"], columns, plain)
    assert without is None or "__kf_decimal_op" not in without[0].lower()
    spark_decimals.register(plain)
    [with_op] = spark_decimals.spark_decimal_columns(["x / y"], columns, plain)
    assert with_op is not None and "__kf_decimal_op" in with_op[0].lower()


def test_a_plain_pyspark_session_divides_and_averages_wide_decimals():
    # an Academy lab's session: DuckDB's own SparkSession on a connection without __kf_decimal_op (C2, E24)
    from duckdb.experimental.spark.context import SparkContext
    from duckdb.experimental.spark.sql import functions as F
    from duckdb.experimental.spark.sql.session import SparkSession  # DuckDB's own: spark_local replaces the export

    from fabric_desktop import spark_compat

    spark_compat.install()
    session = SparkSession(SparkContext("local"))  # its own new connection, not the shared builder's
    df = session.sql("SELECT 'g' AS g, CAST('10' AS DECIMAL(38,18)) AS x, CAST('3' AS DECIMAL(38,18)) AS y")
    quotient = df.select((F.col("x") / F.col("y")).alias("q"))
    assert quotient.dtypes == [("q", "decimal(38,6)")] and quotient.collect()[0][0] == Decimal("3.333333")
    mean = df.groupBy("g").agg(F.avg("x").alias("a"))
    assert mean.dtypes[1] == ("a", "decimal(38,22)") and mean.collect()[0][1] == Decimal(10)
