"""median, percentile_cont and percentile_disc over a window with an ORDER BY or a frame are refused, as Spark 3.5.3
and 4.0.1 stop on them (INVALID_WINDOW_SPEC_FOR_AGGREGATION_FUNC) (WR-198). Spark lets percentile, percentile_approx
and other aggregates run over them, and so does this engine; over PARTITION BY alone all of them run."""
import pytest

from fabric_desktop import spark_windows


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
def W(spark):
    from pyspark.sql import Window
    return Window


@pytest.fixture
def df(spark):
    frame = spark.sql("SELECT * FROM VALUES ('a', 1, 1), ('a', 2, 2), ('b', 7, 3) AS t(g, x, k)")
    frame.createOrReplaceTempView("t")
    return frame


REFUSED = r"\(\) works over a whole partition only, so nothing ran\. "


def _last(frame):
    return [r[-1] for r in frame.orderBy("k").collect()] if "k" in frame.columns else [r[-1] for r in frame.collect()]


@pytest.mark.parametrize("window", [lambda W: W.partitionBy("g").orderBy("k"), lambda W: W.partitionBy("g").rowsBetween(-1, 0),
                                    lambda W: W.orderBy("k").rowsBetween(W.unboundedPreceding, W.unboundedFollowing)])
@pytest.mark.parametrize("column", [lambda F: F.median("x"), lambda F: F.expr("median(x)")])
def test_dataframe_median_over_an_ordered_or_framed_window_is_refused(df, F, W, window, column):
    with pytest.raises(ValueError, match=f"^median{REFUSED}"):
        df.select(column(F).over(window(W)))


def test_the_default_whole_frame_named_explicitly_runs(spark, df, F, W):
    """Spark lets an unordered window name ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING (Fourth)."""
    whole = W.partitionBy("g").rowsBetween(W.unboundedPreceding, W.unboundedFollowing)
    assert _last(df.select("k", F.median("x").over(whole))) == [1.5, 1.5, 7.0]
    for over in ("median(x)", "percentile_cont(0.5) WITHIN GROUP (ORDER BY x)"):
        query = f"SELECT k, {over} OVER (PARTITION BY g ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) FROM t"
        assert _last(spark.sql(query)) == [1.5, 1.5, 7.0]
    with pytest.raises(ValueError, match=f"^median{REFUSED}"):  # RANGE is another frame to Spark's check
        spark.sql("SELECT median(x) OVER (PARTITION BY g RANGE BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) "
                  "FROM t").collect()


@pytest.mark.parametrize(("text", "name"), [("percentile_cont(0.5) WITHIN GROUP (ORDER BY x)", "percentile_cont"),
                                            ("percentile_disc(0.5) WITHIN GROUP (ORDER BY x)", "percentile_disc")])
def test_dataframe_within_group_over_an_ordered_window_is_refused(df, F, W, text, name):
    with pytest.raises(ValueError, match=f"^{name}{REFUSED}"):
        df.select(F.expr(text).over(W.partitionBy("g").orderBy("k")))


def test_dataframe_median_over_a_partition_runs(df, F, W):
    assert _last(df.select("k", F.median("x").over(W.partitionBy("g")))) == [1.5, 1.5, 7.0]
    assert _last(df.select("k", F.expr("median(x)").over(W.partitionBy("g")))) == [1.5, 1.5, 7.0]


def test_percentile_and_others_still_run_over_an_ordered_window(df, F, W):
    ordered = W.partitionBy("g").orderBy("k")
    assert _last(df.select("k", F.percentile("x", 0.5).over(ordered))) == [1.0, 1.5, 7.0]
    assert _last(df.select("k", F.percentile_approx("x", 0.5).over(ordered))) == [1, 1, 7]
    assert _last(df.select("k", F.sum("x").over(ordered))) == [1, 3, 7]


@pytest.mark.parametrize(("over", "name"), [
    ("median(x) OVER (PARTITION BY g ORDER BY k)", "median"),
    ("median(x) OVER (ORDER BY k ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)", "median"),
    ("percentile_cont(0.5) WITHIN GROUP (ORDER BY x) OVER (PARTITION BY g ROWS BETWEEN 1 PRECEDING AND CURRENT ROW)",
     "percentile_cont"),
    ("percentile_disc(0.5) WITHIN GROUP (ORDER BY x) OVER (PARTITION BY g ORDER BY k)", "percentile_disc"),
])
def test_sql_and_select_expr_are_refused(spark, df, over, name):
    with pytest.raises(ValueError, match=f"^{name}{REFUSED}"):
        spark.sql(f"SELECT {over} FROM t").collect()
    with pytest.raises(ValueError, match=f"^{name}{REFUSED}"):
        df.selectExpr(over).collect()


def test_a_named_window_with_an_order_is_refused(spark, df):
    with pytest.raises(ValueError, match=f"^median{REFUSED}"):
        spark.sql("SELECT median(x) OVER w FROM t WINDOW w AS (ORDER BY k)").collect()


@pytest.mark.parametrize(("over", "expected"), [
    ("median(x) OVER (PARTITION BY g)", [1.5, 1.5, 7.0]),
    ("percentile_cont(0.5) WITHIN GROUP (ORDER BY x) OVER (PARTITION BY g)", [1.5, 1.5, 7.0]),
    ("percentile_disc(0.5) WITHIN GROUP (ORDER BY x) OVER (PARTITION BY g)", [1, 1, 7]),
    ("percentile(x, 0.5) OVER (ORDER BY k)", [1.0, 1.5, 2.0]),
])
def test_sql_whole_partitions_and_percentile_run(spark, df, over, expected):
    assert _last(spark.sql(f"SELECT k, {over} FROM t")) == expected


def test_refusal_names_only_the_three():
    assert spark_windows.whole_partition_refusal("median", True, None)
    assert spark_windows.whole_partition_refusal("percentile_disc", False, "ROWS BETWEEN 1 PRECEDING AND CURRENT ROW")
    assert spark_windows.whole_partition_refusal("median", True, spark_windows.WHOLE_FRAME)
    assert spark_windows.whole_partition_refusal("median", False, spark_windows.WHOLE_FRAME) is None
    assert spark_windows.whole_partition_refusal("median", False, None) is None
    assert spark_windows.whole_partition_refusal("percentile", True, "ROWS BETWEEN 1 PRECEDING AND CURRENT ROW") is None
