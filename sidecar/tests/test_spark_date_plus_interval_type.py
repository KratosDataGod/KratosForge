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


def test_weeks_and_parts_of_a_second(df, F):
    # a week is a date unit in Spark, a millisecond or microsecond a timestamp one (WR-1317)
    got = df.select((F.col("dt") + F.expr("INTERVAL 1 WEEK")).alias("a"), (F.col("dt") - F.expr("INTERVAL 2 WEEKS")).alias("b"),
                    (F.col("dt") + F.expr("INTERVAL 3 MILLISECONDS")).alias("c"),
                    (F.col("dt") - F.expr("INTERVAL 5 MICROSECONDS")).alias("d"))
    assert got.dtypes == [("a", "date"), ("b", "date"), ("c", "timestamp"), ("d", "timestamp")]
    first = tuple(got.collect()[0])
    assert first[:2] == (datetime.date(2024, 2, 7), datetime.date(2024, 1, 17))
    assert first[2].replace(tzinfo=None) == datetime.datetime(2024, 1, 31, 0, 0, 0, 3000)
    assert first[3].replace(tzinfo=None) == datetime.datetime(2024, 1, 30, 23, 59, 59, 999995)


def test_the_whole_sum_in_f_expr_or_select_expr(df, F):
    # F.expr("dt + INTERVAL 1 DAY") typed as Column + F.expr("INTERVAL 1 DAY") is (WR-1317)
    got = df.select(F.expr("dt + INTERVAL 1 DAY").alias("a"), F.expr("dt - INTERVAL 1 DAY").alias("b"),
                    F.expr("INTERVAL 2 DAYS + dt").alias("c"), F.expr("dt + INTERVAL 1 MONTH").alias("d"),
                    F.expr("dt + INTERVAL 2 HOURS").alias("e"), F.expr("ts + INTERVAL 1 DAY").alias("f"),
                    F.expr("date_add(dt + INTERVAL 1 MONTH, 1)").alias("g"))
    assert got.dtypes == [("a", "date"), ("b", "date"), ("c", "date"), ("d", "date"), ("e", "timestamp"),
                          ("f", "timestamp"), ("g", "date")]
    first = tuple(got.collect()[0])
    assert first[:4] == (datetime.date(2024, 2, 1), datetime.date(2024, 1, 30), datetime.date(2024, 2, 2),
                         datetime.date(2024, 2, 29))
    assert first[4].replace(tzinfo=None) == datetime.datetime(2024, 1, 31, 2, 0)
    assert first[6] == datetime.date(2024, 3, 1)
    picked = df.selectExpr("dt + INTERVAL 3 DAYS AS r")
    assert picked.dtypes == [("r", "date")] and picked.collect()[0][0] == datetime.date(2024, 2, 3)
