"""createDataFrame with a timestamp field and a datetime with no time zone works on every DuckDB (WR-1150).

DuckDB 1.x's createDataFrame with a schema makes each value a duckdb.Value of the field's type, and its Value can't
make a TIMESTAMP WITH TIME ZONE of a naive datetime: createDataFrame([(datetime(2024, 3, 10, 1, 30, 15),)],
"ts timestamp") stopped with "Could not convert 'datetime' to type TIMESTAMP WITH TIME ZONE". DuckDB 2.0 read it.
Spark reads it as that wall-clock time in the session's time zone (UTC here), as PySpark 3.5.3 does.
"""

from __future__ import annotations

import datetime

import pytest

from fabric_desktop.notebook import Kernel


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


def _wall(value):
    return None if value is None else value.replace(tzinfo=None)


@pytest.mark.parametrize("schema", ["ts timestamp, n int", "STRUCT"])
def test_a_naive_datetime_in_a_timestamp_field_is_read_as_its_wall_clock_time(
    spark, schema
):
    from pyspark.sql.types import IntegerType, StructField, StructType, TimestampType

    rows = [
        (datetime.datetime(2024, 3, 10, 1, 30, 15), 1),
        (None, 2),
        (datetime.datetime(1970, 1, 1), 3),
    ]
    if schema == "STRUCT":
        schema = StructType(
            [StructField("ts", TimestampType()), StructField("n", IntegerType())]
        )
    frame = spark.createDataFrame(rows, schema)
    assert frame.dtypes == [("ts", "timestamp"), ("n", "int")]
    assert [(_wall(r[0]), r[1]) for r in frame.orderBy("n").collect()] == rows
    texts = [
        r[0] for r in frame.orderBy("n").selectExpr("CAST(ts AS STRING)").collect()
    ]
    assert texts == ["2024-03-10 01:30:15", None, "1970-01-01 00:00:00"]


def test_a_time_zone_aware_datetime_and_nan_still_work(spark):
    aware = datetime.datetime(2024, 3, 10, 1, 30, 15, tzinfo=datetime.timezone.utc)
    frame = spark.createDataFrame([(aware, float("nan"))], "ts timestamp, d double")
    got = frame.collect()[0]
    assert _wall(got[0]) == datetime.datetime(2024, 3, 10, 1, 30, 15)
    assert got[1] != got[1]  # NaN stays NaN
