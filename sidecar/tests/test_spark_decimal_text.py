"""A decimal cast to STRING as Spark 3.5 writes it (WR-159): Decimal.toString is Java's
BigDecimal.toPlainString, which puts a 0 before the point of a value with no whole digits ('0.5',
'-0.0000006', '0.00'). DuckDB wrote '.5' and '-.0000006' for a decimal whose precision equals its scale.
Expected values worked out from Spark 3.5.3's Decimal.scala; not run against a live Spark."""
from __future__ import annotations

from decimal import Decimal

import duckdb
import pytest

from fabric_desktop import sql
from fabric_desktop.notebook import Kernel


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    return Kernel().namespace["spark"]


# (value, type, Spark's text)
CASES = [("0.5", "1,1", "0.5"), ("-0.5", "1,1", "-0.5"), ("-0.0000006", "7,7", "-0.0000006"), ("0", "2,2", "0.00"),
         ("0.05", "2,2", "0.05"), ("-0.5", "38,38", "-0." + "5" + "0" * 37), ("0.5", "3,1", "0.5"),
         ("-12.5", "3,1", "-12.5"), ("7", "1,0", "7"), ("0", "1,0", "0"), ("-0.25", "4,2", "-0.25")]


def test_spark_sql_writes_a_0_before_the_point(spark):
    query = ", ".join(f"CAST(CAST({v} AS DECIMAL({t})) AS STRING)" for v, t, _ in CASES)
    assert list(spark.sql(f"SELECT {query}").collect()[0]) == [want for _, _, want in CASES]


def test_column_cast_and_concat_write_a_0_before_the_point(spark):
    from pyspark.sql import functions as F
    for value, size, want in CASES:
        frame = spark.createDataFrame([(Decimal(value),)], f"d decimal({size})")
        assert frame.select(frame.d.cast("string")).collect()[0][0] == want
        assert frame.select(F.concat(F.lit("v="), frame.d.cast("string"))).collect()[0][0] == "v=" + want
    frame = spark.createDataFrame([(Decimal("-0.5"),), (None,)], "d decimal(1,1)")
    assert [r[0] for r in frame.select(frame.d.cast("string")).collect()] == ["-0.5", None]
    frame.createOrReplaceTempView("d")
    assert [r[0] for r in spark.sql("SELECT 'v=' || d FROM d").collect()] == ["v=-0.5", None]


def test_other_types_keep_their_text(spark):
    row = spark.sql("SELECT CAST(0.5D AS STRING), CAST('.5' AS STRING), CAST(5 AS STRING), "
                    "CAST(CAST('2026-01-02' AS DATE) AS STRING)").collect()[0]
    assert tuple(row) == ("0.5", ".5", "5", "2026-01-02")


def test_databricks_sql_writes_a_0_before_the_point():
    from fabric_desktop.engines.local_sql import _databricks
    query = "SELECT CAST(CAST(0.5 AS DECIMAL(1,1)) AS STRING), concat('a', CAST(-0.0000006 AS DECIMAL(7,7)))"
    assert duckdb.connect().sql(sql.duckdb_sql(_databricks(query)[-1])).fetchall() == [("0.5", "a-0.0000006")]
