"""WR-172: median, percentile and percentile_cont over a DECIMAL give the double Spark gives. Spark 3.5's Percentile
reads each value as a double before it interpolates (Percentile.scala, toDoubleValue); DuckDB's quantile of a
decimal interpolated in the decimal's own scale, so the median of 1 and 2 as DECIMAL(10,0) was 1, not 1.5, and
1.5.6 and 2.0 rounded -0.255 differently (-0.26 and -0.25). Found by the WR-171 differential. Expected values worked
out from Spark 3.5.3's source; not run against a live Spark."""
from __future__ import annotations

import pytest

from fabric_desktop import databricks_coverage


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    from fabric_desktop.notebook import Kernel
    return Kernel().namespace["spark"]


V = ("FROM VALUES (CAST(1 AS DECIMAL(10,0)), CAST(-0.50 AS DECIMAL(10,2)), 1), "
     "(CAST(2 AS DECIMAL(10,0)), CAST(-0.01 AS DECIMAL(10,2)), 2) AS t(a, b, i)")


@pytest.mark.parametrize(("value", "want", "kind"), [
    ("median(a)", 1.5, "double"),
    ("median(b)", -0.255, "double"),
    ("percentile(a, 0.5)", 1.5, "double"),
    ("percentile(b, array(0.5, 0.25))", [-0.255, -0.3775], "array<double>"),
    ("percentile_cont(0.5) WITHIN GROUP (ORDER BY b)", -0.255, "double"),
    ("percentile_cont(0.25) WITHIN GROUP (ORDER BY b DESC)", -0.1325, "double"),
    ("median(a) FILTER (WHERE i > 0)", 1.5, "double"),
    ("median(i)", 1.5, "double"),  # an int: as before
])
def test_an_exact_percentile_of_a_decimal_is_spark_s_double(spark, value, want, kind):
    df = spark.sql(f"SELECT {value} AS v {V}")
    assert (df.collect()[0][0], df.dtypes[0][1]) == (want, kind)


@pytest.mark.parametrize(("value", "want", "kind"), [
    # a value from the column, in its type, as before
    ("percentile_disc(0.5) WITHIN GROUP (ORDER BY b)", "-0.50", "decimal(10,2)"),
    ("percentile_approx(b, 0.5)", "-0.50", "decimal(10,2)"),
    # avg keeps Spark's decimal, stddev its double, as before
    ("avg(b)", "-0.255000", "decimal(14,6)"),
])
def test_a_percentile_from_the_column_and_avg_keep_their_type(spark, value, want, kind):
    df = spark.sql(f"SELECT {value} AS v {V}")
    assert (str(df.collect()[0][0]), df.dtypes[0][1]) == (want, kind)


def test_a_window_s_median_of_a_decimal(spark):
    rows = spark.sql(f"SELECT i, median(b) OVER () AS m {V} ORDER BY i").collect()
    assert [tuple(r) for r in rows] == [(1, -0.255), (2, -0.255)]


def test_a_frame_s_median_of_a_decimal(spark):
    from pyspark.sql import Window
    from pyspark.sql import functions as F
    df = spark.sql(f"SELECT a, b, i, 7 g {V}")
    out = df.agg(F.median("a"), F.median(F.col("b")).alias("m"))
    assert out.columns == ["median(a)", "m"] and tuple(out.collect()[0]) == (1.5, -0.255)
    assert df.groupBy("g").agg(F.median("a")).collect()[0][1] == 1.5
    assert df.select(F.median("b").over(Window.partitionBy("g"))).collect()[0][0] == -0.255


def test_databricks_sql_s_median_of_a_decimal():
    rows = databricks_coverage.run(f"SELECT median(a), percentile(b, 0.25) {V}", databricks_coverage.connect())
    assert rows == [["float:1.5", "float:-0.3775"]]
