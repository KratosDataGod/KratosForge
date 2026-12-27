"""Decimals joined by concat(...) or || with no string literal in the join, written as Spark 3.5 writes a
decimal as text (WR-161). Spark casts each part to string (Cast with ANSI off on the Spark lane:
Decimal.toString, Java's BigDecimal.toString), so concat(d, d) of a DECIMAL(1,1) 0.5 is '0.50.5', where DuckDB
wrote '.5.5', and -0.0000006 is '-6E-7'. Arrays still join as arrays, and a NULL part makes the whole NULL.
Expected values worked out from Spark 3.5.3's Concat, Decimal.scala and ToStringBase.scala and Java's
BigDecimal; not run against a live Spark."""
from __future__ import annotations

from decimal import Decimal

import pytest

from fabric_desktop.notebook import Kernel


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    session = Kernel().namespace["spark"]
    session.sql("SELECT CAST(0.5 AS DECIMAL(1,1)) h, CAST(-0.0000006 AS DECIMAL(7,7)) d, CAST(0 AS DECIMAL(38,18)) z, "
                "CAST(NULL AS DECIMAL(3,1)) n, CAST(12.5 AS DECIMAL(3,1)) e, 7 i").createOrReplaceTempView("t")
    return session


def test_sql_concat_and_pipes_of_decimal_columns(spark):
    row = spark.sql("SELECT concat(h, h), h || d, concat(d, z), concat(h, i), concat(h, n), e || h, "
                    "concat(e / 3, h), concat_ws('-', h, d) FROM t").collect()[0]
    assert tuple(row) == ("0.50.5", "0.5-6E-7", "-6E-70E-18", "0.57", None, "12.50.5", "4.1666670.5", "0.5--6E-7")


def test_sql_concat_of_decimal_arrays_still_joins_arrays(spark):
    row = spark.sql("SELECT concat(array(h), array(h)), array(h) || array(d) FROM t").collect()[0]
    assert [list(v) for v in row] == [[Decimal("0.5"), Decimal("0.5")], [Decimal("0.5"), Decimal("-6E-7")]]


def test_dataframe_concat_of_decimal_columns(spark):
    from pyspark.sql import functions as F
    frame = spark.table("t")
    assert frame.select(F.concat(frame.h, frame.d)).collect()[0][0] == "0.5-6E-7"
    assert frame.select(F.concat(F.col("h"), F.col("n"))).collect()[0][0] is None
    # A column whose DuckDB SQL sqlglot can't read back beside it leaves the concat still fixed.
    row = frame.select(F.concat(frame.h, frame.d), (frame.h + 1).cast("string"), frame.i == F.lit("7")).collect()[0]
    assert tuple(row) == ("0.5-6E-7", "1.5", True)


def test_other_types_keep_duckdb_s_join(spark):
    row = spark.sql("SELECT concat('a', 'b'), concat(i, i), 'x' || i, concat(CAST(1.5 AS DOUBLE), 'y') FROM t"
                    ).collect()[0]
    assert tuple(row) == ("ab", "77", "x7", "1.5y")
