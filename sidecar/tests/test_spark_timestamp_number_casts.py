"""A timestamp cast to a double, float, decimal or boolean, as Spark casts it: its seconds since 1970 (UTC) with the
microseconds as a fraction, and a boolean that is false only at 1970-01-01 00:00:00 UTC. Before WR-1059 the DataFrame
cast (and spark.sql's casts to a decimal or boolean of a timestamp written in the query) gave NULL with no error.
Expected answers were checked on Apache Spark 3.5.3; Spark 4.0.1 gives the same numbers, and with ANSI mode on (its
default) refuses the boolean cast and stops where a decimal doesn't fit, where 3.5 gives NULL."""
from decimal import Decimal

import pytest


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    from fabric_desktop.notebook import Kernel
    return Kernel().namespace["spark"]


@pytest.fixture
def F(spark):
    from pyspark.sql import functions
    return functions


@pytest.fixture
def tv(spark):
    spark.sql("SELECT * FROM VALUES (1, TIMESTAMP'2024-01-31 10:30:00.123456'), (2, TIMESTAMP'1969-12-31 23:59:59.999999'),"
              " (3, TIMESTAMP'1970-01-01 00:00:00'), (4, NULL) AS v(id, ts)").createOrReplaceTempView("tv")
    return spark.table("tv")


def _rows(frame):
    return sorted(tuple(r) for r in frame.collect())


_DOUBLES = [1706697000.123456, -1e-06, 0.0, None]
_FLOATS = [1706696960.0, -9.999999974752427e-07, 0.0, None]
_DECIMALS = [Decimal("1706697000.123456"), Decimal("-0.000001"), Decimal("0.000000"), None]
_BOOLEANS = [True, True, False, None]


def test_dataframe_casts(tv, F):
    got = tv.select("id", F.col("ts").cast("double").alias("d"), F.col("ts").cast("float").alias("f"),
                    F.col("ts").cast("decimal(20,6)").alias("m"), F.col("ts").cast("boolean").alias("b"))
    assert got.dtypes == [("id", "int"), ("d", "double"), ("f", "float"), ("m", "decimal(20,6)"), ("b", "boolean")]
    assert _rows(got) == [(i + 1, *v) for i, v in enumerate(zip(_DOUBLES, _FLOATS, _DECIMALS, _BOOLEANS, strict=True))]


def test_dataframe_cast_by_type_object(tv):
    from pyspark.sql.types import DoubleType
    assert [r[1] for r in _rows(tv.select("id", tv.ts.cast(DoubleType())))] == _DOUBLES


def test_select_expr_casts(tv):
    got = tv.selectExpr("id", "CAST(ts AS DOUBLE) AS d", "CAST(ts AS BOOLEAN) AS b")
    assert _rows(got) == [(i + 1, d, b) for i, (d, b) in enumerate(zip(_DOUBLES, _BOOLEANS, strict=True))]


def test_spark_sql_casts_of_a_column(spark, tv):
    got = spark.sql("SELECT id, CAST(ts AS DOUBLE), CAST(ts AS FLOAT), CAST(ts AS DECIMAL(20,6)), CAST(ts AS BOOLEAN), "
                    "CAST(ts AS DECIMAL(8,1)) FROM tv")
    assert _rows(got) == [(1, _DOUBLES[0], _FLOATS[0], _DECIMALS[0], True, None),
                          (2, _DOUBLES[1], _FLOATS[1], _DECIMALS[1], True, Decimal("0.0")),
                          (3, 0.0, 0.0, _DECIMALS[2], False, Decimal("0.0")), (4, None, None, None, None, None)]


def test_spark_sql_casts_of_a_timestamp_written_in_the_query(spark):
    got = spark.sql("SELECT CAST(CAST('2024-01-01 00:00:01.5' AS TIMESTAMP) AS DECIMAL(12,2)) a, "
                    "CAST(TIMESTAMP'1970-01-01 00:00:00' AS BOOLEAN) b, CAST(to_timestamp('2024-01-01') AS BOOLEAN) c")
    assert got.dtypes == [("a", "decimal(12,2)"), ("b", "boolean"), ("c", "boolean")]
    assert _rows(got) == [(Decimal("1704067201.50"), False, True)]


def test_a_timestamp_as_a_filter(spark, tv):
    assert _rows(spark.sql("SELECT id FROM tv WHERE CAST(ts AS BOOLEAN)")) == [(1,), (2,)]
