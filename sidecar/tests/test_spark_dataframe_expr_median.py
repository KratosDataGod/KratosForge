"""F.expr and selectExpr quantiles of an interval column (WR-189): F.expr's Spark median, percentile and
percentile_cont give an interval, as F.median and F.percentile do (WR-188, WR-192). F.expr's text comes back from
DuckDB with its cast to DOUBLE around the whole call (list_transform(main.list_value(median(i)), ...)[1] on 1.5,
(LIST_TRANSFORM([MEDIAN(i)], LAMBDA kf_cast : ...))[1] on 2.0), which the interval rewrite now takes off as it does
spark.sql's. Expected values are Spark 4.0.1's, on the rows below."""
from datetime import timedelta

import pytest

from test_spark_dataframe_percentile import ROWS

DAY = timedelta(days=1)
A = timedelta(days=1, hours=12)  # g = 'a': 1 day, 2 days, 36 hours
B = timedelta(microseconds=-1)  # g = 'b': -1 and -2 microseconds, cut toward zero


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
    return spark.sql(ROWS)


@pytest.mark.parametrize("text", ["median(i)", "percentile(i, 0.5)", "percentile_cont(0.5) WITHIN GROUP (ORDER BY i)"])
def test_expr_quantile_of_an_interval_is_an_interval(df, F, text):
    row = df.agg(F.expr(text)).collect()[0]
    assert row[0] == DAY
    assert row.__fields__[0] == (text if text != "percentile(i, 0.5)" else "percentile(i, 0.5, 1)")


def test_expr_median_of_an_interval_by_group(df, F):
    assert [tuple(r) for r in df.groupBy("g").agg(F.expr("median(i)")).orderBy("g").collect()] == [("a", A), ("b", B)]


def test_expr_median_of_an_interval_is_typed_as_one(df, F):
    assert df.agg(F.expr("median(i)")).dtypes == [("median(i)", "interval day to second")]


def test_select_expr_median_of_an_interval(df):
    assert df.selectExpr("median(i) AS z").collect()[0]["z"] == DAY


def test_expr_median_with_filter_over_and_arithmetic(df, F):
    row = df.agg(F.expr("median(i) FILTER (WHERE x > 1)"), F.expr("median(i) + INTERVAL 1 DAY")).collect()[0]
    assert tuple(row) == (A, 2 * DAY)
    over = df.select("g", F.expr("median(i) OVER (PARTITION BY g)").alias("w")).orderBy("g").collect()
    assert [r["w"] for r in over] == [A, A, A, B, B]


def test_expr_percentile_list_of_an_interval(df, F):
    got = df.agg(F.expr("percentile(i, array(0.1, 0.9))")).collect()[0][0]
    assert got == [B, timedelta(days=1, hours=19, minutes=12)]


def test_expr_median_of_numbers_is_still_a_double(df, F):
    assert df.agg(F.expr("median(x)")).collect()[0][0] == 3.0
    assert df.agg(F.expr("median(x)")).dtypes == [("median(x)", "double")]
