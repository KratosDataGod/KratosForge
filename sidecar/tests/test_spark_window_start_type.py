"""window(time, duration)'s start and end types in Spark SQL, as Spark 3.5.3 types them (WR-1304).

Spark's window over a timestamp, a date or text is a struct of timestamps; over a timestamp_ntz it is a struct
of timestamp_ntz. This PC typed every window timestamp_ntz. Values are compared without a time zone: a
timestamp collects here as any timestamp column does on the DuckDB in use (UTC on 1.x)."""

from __future__ import annotations

import datetime as dt

import pytest

from fabric_desktop.notebook import Kernel

ROWS = (
    "FROM VALUES (TIMESTAMP'2024-01-01 10:30:00', TIMESTAMP_NTZ'2024-01-01 10:30:00', DATE'2024-01-01', "
    "'2024-01-01 10:30:00') AS t(ts, n, d, s)"
)


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


@pytest.mark.parametrize(
    ("column", "kind"),
    [
        ("ts", "timestamp"),
        ("d", "timestamp"),
        ("s", "timestamp"),
        ("n", "timestamp_ntz"),
    ],
)
def test_window_struct_is_typed_by_its_time(spark, column, kind):
    df = spark.sql(f"SELECT window({column}, '1 day') AS w {ROWS}")
    assert df.dtypes == [("w", f"struct<start:{kind},end:{kind}>")]
    start = df.collect()[0].w.start
    assert start.replace(tzinfo=None) == dt.datetime(2024, 1, 1)


def test_window_start_typeof_is_timestamp(spark):
    assert (
        spark.sql(f"SELECT typeof(window(ts, '1 day').start) {ROWS}").collect()[0][0]
        == "timestamp"
    )


def test_grouped_window_columns_keep_spark_types(spark):
    df = spark.sql(
        f"SELECT window.start, window.end, count(*) AS c {ROWS} GROUP BY window(ts, '1 hour')"
    )
    assert df.dtypes == [("start", "timestamp"), ("end", "timestamp"), ("c", "bigint")]
    start, end, count = df.collect()[0]
    assert (start.replace(tzinfo=None), end.replace(tzinfo=None), count) == (
        dt.datetime(2024, 1, 1, 10),
        dt.datetime(2024, 1, 1, 11),
        1,
    )
    ntz = spark.sql(
        f"SELECT window.start, count(*) AS c {ROWS} GROUP BY window(n, '1 hour')"
    )
    assert ntz.dtypes == [("start", "timestamp_ntz"), ("c", "bigint")]
