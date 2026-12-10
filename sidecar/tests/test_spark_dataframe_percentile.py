"""F.percentile in the DataFrame API (WR-188), as Spark's percentile in Spark SQL (WR-172, WR-178).

Spark's Percentile reads the values as doubles and interpolates them, giving a double (an array of doubles for a
list of percentages); of an ANSI interval column it gives an interval of the same kind, cut toward zero. Each
expected value below was run in Apache Spark 4.0.1 (pyspark, local) on the same rows. A month shows here as 30
days, as any year-month interval a frame collects does; pyspark can't collect one at all.
"""

from __future__ import annotations

from datetime import timedelta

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


ROWS = ("SELECT * FROM VALUES ('a', 1, CAST(1 AS DECIMAL(10,0)), 1.0D, INTERVAL '1' DAY, INTERVAL '1' MONTH), "
        "('a', 2, CAST(2 AS DECIMAL(10,0)), 2.0D, INTERVAL '2' DAY, INTERVAL '2' MONTH), "
        "('a', 4, CAST(4 AS DECIMAL(10,0)), 8.0D, INTERVAL '36' HOUR, INTERVAL '5' MONTH), "
        "('b', 7, CAST(7 AS DECIMAL(10,0)), NULL, INTERVAL '-1' MICROSECOND, INTERVAL '-1' MONTH), "
        "('b', NULL, NULL, 3.0D, INTERVAL '-2' MICROSECOND, INTERVAL '-2' MONTH) AS t(g, x, d, f, i, m)")


@pytest.fixture
def df(spark):
    return spark.sql(ROWS)


def one(frame):
    return list(frame.collect()[0])


def test_numbers_interpolated_as_doubles(df, F):
    assert one(df.select(F.percentile("x", 0.5), F.percentile("d", 0.3), F.percentile("f", 0.9))) == [
        3.0, pytest.approx(1.9), pytest.approx(6.500000000000001)]  # a decimal is read as a double too


def test_a_list_of_percentages_gives_a_list(df, F):
    assert one(df.select(F.percentile("x", [0.25, 0.75]), F.percentile("x", (0.0, 1.0)))) == [[1.75, 4.75], [1.0, 7.0]]


def test_columns_are_named_as_spark_names_them(df, F):
    got = df.select(F.percentile("x", 0.5), F.percentile("x", [0.25, 0.75]), F.percentile(F.col("d"), 0.3),
                    F.percentile("x", 0.5, 1)).columns
    assert got == ["percentile(x, 0.5, 1)", "percentile(x, array(0.25, 0.75), 1)", "percentile(d, 0.3, 1)",
                   "percentile(x, 0.5, 1)"]


def test_lit_percentage(df, F):
    assert one(df.select(F.percentile("x", F.lit(0.5)))) == [3.0]


def test_an_interval_column_gives_an_interval(df, F):
    got = one(df.select(F.percentile("i", 0.5), F.percentile("i", [0.1, 0.9]), F.percentile("m", 0.5)))
    assert got == [timedelta(days=1), [timedelta(microseconds=-1), timedelta(days=1, hours=19, minutes=12)],
                   timedelta(days=30)]  # -1.2 us is cut toward zero, as Spark's toLong cuts it


def test_types(df, F):
    got = df.select(F.percentile("x", 0.5).alias("a"), F.percentile("x", [0.5]).alias("b"),
                    F.percentile("i", 0.5).alias("c"), F.percentile("i", [0.5]).alias("e")).dtypes
    assert got == [("a", "double"), ("b", "array<double>"), ("c", "interval day to second"),
                   ("e", "array<interval day to second>")]


def test_group_by_and_window(df, F):
    from pyspark.sql import Window
    got = sorted(df.groupBy("g").agg(F.percentile("x", 0.5).alias("p"), F.percentile("i", 0.5).alias("q")).collect())
    assert [list(r) for r in got] == [["a", 2.0, timedelta(days=1, hours=12)], ["b", 7.0, timedelta(microseconds=-1)]]
    over = df.select("g", F.percentile("x", 0.5).over(Window.partitionBy("g")).alias("w")).collect()
    assert sorted((r["g"], r["w"]) for r in over) == [("a", 2.0)] * 3 + [("b", 7.0)] * 2


def test_no_rows_gives_null(df, F):
    assert one(df.where("x > 100").select(F.percentile("x", 0.5), F.percentile("x", [0.5]))) == [None, None]


@pytest.mark.parametrize("percentage", [1.5, -0.1, [0.5, 2.0], "0.5", True])
def test_a_percentage_outside_0_to_1_is_refused(F, percentage):
    with pytest.raises(ValueError, match="percentage must be a number from 0.0 to 1.0"):
        F.percentile("x", percentage)


@pytest.mark.parametrize("frequency", [2, 0, "x"])
def test_a_frequency_other_than_1_is_refused(F, frequency):
    """Spark counts each value that many times; the rows here would count once (as Spark SQL's refusal, WR-177)."""
    with pytest.raises(ValueError, match="frequency other than 1 isn't supported"):
        F.percentile("x", 0.5, frequency)


def test_a_literal_frequency_of_1_is_taken_and_other_literals_refused(F, spark):
    """Spark takes lit(1) as the frequency 1; lit(2) and lit(1.5) are refused as any other frequency is."""
    df = spark.createDataFrame([(1,), (2,), (4,)], ["x"])
    assert df.agg(F.percentile("x", 0.5, F.lit(1))).collect()[0][0] == 2.0
    for other in (F.lit(2), F.lit(1.5), F.col("x")):
        with pytest.raises(ValueError, match="frequency other than 1 isn't supported"):
            F.percentile("x", 0.5, other)
