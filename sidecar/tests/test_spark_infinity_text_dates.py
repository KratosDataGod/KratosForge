"""Text 'infinity', '-infinity' or 'epoch' in a column cast to a date or timestamp is NULL, as Spark's cast gives
(with ANSI off). DuckDB's cast reads them as its own words (9999-12-31, 0001-01-01, 1970-01-01), which this PC
answered before WR-1315. Expected answers were checked on Apache Spark 3.5.3; Spark 4.0.1, with ANSI on, stops on
such text instead."""
import datetime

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
def df(spark):
    out = spark.createDataFrame([("Infinity",), ("-infinity",), (" INFINITY ",), ("2024-01-31",), ("epoch",),
                                 ("Epoch ",), (None,)], "s string")
    out.createOrReplaceTempView("iv")
    return out


def _plain(value):
    return value.replace(tzinfo=None) if isinstance(value, datetime.datetime) else value


_DAY = datetime.date(2024, 1, 31)
_STAMP = datetime.datetime(2024, 1, 31)


def test_dataframe_casts(df):
    from pyspark.sql import functions as F
    got = df.select(F.col("s").cast("date"), F.col("s").cast("timestamp"), F.to_date("s"))
    assert [tuple(_plain(v) for v in r) for r in got.collect()] == [
        (None, None, None)] * 3 + [(_DAY, _STAMP, _DAY)] + [(None, None, None)] * 3


def test_spark_sql_casts(spark, df):
    got = spark.sql("SELECT CAST(s AS DATE), CAST(s AS TIMESTAMP), CAST('infinity' AS TIMESTAMP), "
                    "CAST('-Infinity' AS DATE) FROM iv")
    assert [tuple(_plain(v) for v in r) for r in got.collect()] == [
        (None,) * 4] * 3 + [(_DAY, _STAMP, None, None)] + [(None,) * 4] * 3
