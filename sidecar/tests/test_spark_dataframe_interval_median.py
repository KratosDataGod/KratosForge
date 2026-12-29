"""F.median of an interval column in the DataFrame API (WR-192), as median of an interval in Spark SQL (WR-178).

Spark's Percentile takes an ANSI interval and gives one of the same kind, cut toward zero. F.median reads its column
as a double (WR-172), and DuckDB's cast of an INTERVAL to DOUBLE is NULL, so an interval column's median was a NULL
double in select, agg, groupBy().agg() and over a window. Expected values are worked out from Spark's rule, not run
on Spark: UNVERIFIED there. A month shows here as 30 days, as any year-month interval a frame collects does.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from fabric_desktop.spark_aggregates import MIXED_INTERVALS


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    from fabric_desktop.notebook import Kernel
    return Kernel().namespace["spark"]


ROWS = ("SELECT * FROM VALUES ('a', INTERVAL '1' DAY, INTERVAL '1' MONTH, 1.0D), "
        "('a', INTERVAL '2' DAY, INTERVAL '2' MONTH, 2.0D), ('b', INTERVAL '3' HOUR, INTERVAL '5' YEAR, 4.0D), "
        "('c', INTERVAL '-1' MICROSECOND, INTERVAL '-1' MONTH, 8.0D), "
        "('c', INTERVAL '-2' MICROSECOND, INTERVAL '-2' MONTH, 16.0D) AS t(g, x, m, f)")


@pytest.fixture
def df(spark):
    return spark.sql(ROWS)


def test_select_gives_an_interval_and_numbers_still_a_double(df):
    from pyspark.sql import functions as F
    out = df.select(F.median("x"), F.median("m"), F.median("f"))
    assert out.columns == ["median(x)", "median(m)", "median(f)"]
    assert out.dtypes[2] == ("median(f)", "double") and out.dtypes[0][1].startswith("interval")
    # 3 hours is the middle of -2 µs, -1 µs, 3 hours, 1 day, 2 days; 1 month of -2, -1, 1, 2, 60 months
    assert tuple(out.collect()[0]) == (timedelta(hours=3), timedelta(days=30), 4.0)


def test_agg_keeps_an_alias(df):
    from pyspark.sql import functions as F
    out = df.agg(F.median("x"), F.median(F.col("m")).alias("mm"))
    assert out.columns == ["median(x)", "mm"]
    assert tuple(out.collect()[0]) == (timedelta(hours=3), timedelta(days=30))


def test_group_by_cuts_toward_zero(df):
    from pyspark.sql import functions as F
    out = df.groupBy("g").agg(F.median("x").alias("mx"), F.median("m")).orderBy("g").collect()
    # a: 1.5 days, and 1.5 months cut to 1; c: -1.5 µs cut to -1 µs, and -1.5 months cut to -1
    assert [tuple(r) for r in out] == [
        ("a", timedelta(days=1, hours=12), timedelta(days=30)),
        ("b", timedelta(hours=3), timedelta(days=1800)),
        ("c", timedelta(microseconds=-1), timedelta(days=-30)),
    ]


def test_over_a_window(df):
    from pyspark.sql import Window
    from pyspark.sql import functions as F
    out = df.select("g", F.median("x").over(Window.partitionBy("g")).alias("w")).orderBy("g").collect()
    assert [r[1] for r in out] == [timedelta(days=1, hours=12)] * 2 + [timedelta(hours=3)] + \
        [timedelta(microseconds=-1)] * 2


def test_intervals_of_both_kinds_are_refused_by_name(spark):
    from pyspark.sql import functions as F
    df = spark.sql("SELECT * FROM VALUES (INTERVAL '1' DAY), (INTERVAL '1' MONTH) AS t(x)")
    with pytest.raises(Exception, match="intervals are either year-month or day-time") as caught:
        df.select(F.median("x")).collect()
    assert MIXED_INTERVALS.format(name="median").split(":")[0] in str(caught.value)


def test_the_rules_gate_lets_an_interval_median_through():
    """decimal_rules_apply (WR-181's early return, and spark_compat's cache) passes F.median of an interval column on
    to the rewrite, and still skips a frame with an interval but no quantile."""
    from fabric_desktop.spark_decimals import decimal_rules_apply
    columns = [("g", "VARCHAR"), ("x", "INTERVAL")]
    assert decimal_rules_apply(["median(CAST(x AS DOUBLE))"], columns)
    assert decimal_rules_apply(["quantile_cont(x, 0.5)"], columns)
    assert not decimal_rules_apply(["x"], columns)
    assert not decimal_rules_apply(["median(f)"], [("f", "DOUBLE")])
