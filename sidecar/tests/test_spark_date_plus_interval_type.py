"""A date column plus or minus F.expr("INTERVAL n DAY") (or months, years) is a date, as Spark gives it, and plus
hours, minutes or seconds it is Spark's timestamp. Before WR-1314 DuckDB's date + interval made every one a
timestamp without a time zone (timestamp_ntz). Expected answers were checked on Apache Spark 3.5.3 and 4.0.1."""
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
def F(spark):
    from pyspark.sql import functions
    return functions


@pytest.fixture
def df(spark):
    return spark.sql("SELECT * FROM VALUES (DATE'2024-01-31', TIMESTAMP'2024-01-31 10:00:00'), "
                     "(CAST(NULL AS DATE), CAST(NULL AS TIMESTAMP)) AS v(dt, ts)")


def test_date_plus_and_minus_intervals(df, F):
    got = df.select((F.col("dt") + F.expr("INTERVAL 1 DAY")).alias("a"), (F.col("dt") - F.expr("INTERVAL 2 DAYS")).alias("b"),
                    (F.expr("INTERVAL '3' DAY") + F.col("dt")).alias("c"), (F.col("ts") + F.expr("INTERVAL 1 DAY")).alias("d"),
                    (F.col("dt") + F.expr("INTERVAL 5 HOURS")).alias("e"), (F.col("dt") + F.expr("INTERVAL 1 MONTH")).alias("f"))
    assert got.dtypes == [("a", "date"), ("b", "date"), ("c", "date"), ("d", "timestamp"), ("e", "timestamp"),
                          ("f", "date")]
    rows = [tuple(r) for r in got.collect()]
    assert rows[0][:3] == (datetime.date(2024, 2, 1), datetime.date(2024, 1, 29), datetime.date(2024, 2, 3))
    assert rows[0][5] == datetime.date(2024, 2, 29)
    assert [(v.replace(tzinfo=None) if v else v) for v in rows[0][3:5]] == [datetime.datetime(2024, 2, 1, 10, 0),
                                                                           datetime.datetime(2024, 1, 31, 5, 0)]
    assert rows[1] == (None,) * 6


def test_with_column_keeps_the_date(df, F):
    got = df.withColumn("n", F.col("dt") + F.expr("INTERVAL 1 DAY")).select("n")
    assert got.dtypes == [("n", "date")]
    assert [r.n for r in got.collect()] == [datetime.date(2024, 2, 1), None]
