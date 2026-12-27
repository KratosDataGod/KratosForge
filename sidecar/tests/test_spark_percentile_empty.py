"""percentile and percentile_approx of an empty array of percentages give NULL, as Spark 3.5.3 and 4.0.1 answer
(checked on both), as an aggregate, per group, over a window and through the DataFrame API (WR-199). DuckDB's
quantile of rows gave an empty array, so this engine answered [] where Spark answers NULL."""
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
def W(spark):
    from pyspark.sql import Window
    return Window


@pytest.fixture
def df(spark):
    frame = spark.sql("SELECT g, x, make_dt_interval(0, 0, 0, x) AS i FROM VALUES ('a', 1), ('a', 2), ('b', 7) AS t(g, x)")
    frame.createOrReplaceTempView("t")
    return frame


def _rows(frame):
    return [tuple(r) for r in frame.collect()]


@pytest.mark.parametrize(("query", "name", "kind", "rows"), [
    ("SELECT percentile_approx(x, array()) FROM t", "percentile_approx(x, array(), 10000)", "array<int>", [(None,)]),
    ("SELECT approx_percentile(x, array(), 100) FROM t", "approx_percentile(x, array(), 100)", "array<int>", [(None,)]),
    ("SELECT percentile(x, array()) FROM t", "percentile(x, array(), 1)", "array<double>", [(None,)]),
    ("SELECT percentile(i, array()) FROM t", "percentile(i, array(), 1)", "array<interval day to second>", [(None,)]),
    ("SELECT percentile(x, array()) FILTER (WHERE x > 1) FROM t", "percentile(x, array(), 1) FILTER (WHERE (x > 1))",
     "array<double>", [(None,)]),
    ("SELECT percentile_approx(x, array()) FROM t WHERE x > 100", "percentile_approx(x, array(), 10000)", "array<int>",
     [(None,)]),
])
def test_sql_aggregate_of_no_percentages_is_null(spark, df, query, name, kind, rows):
    result = spark.sql(query)
    assert result.dtypes == [(name, kind)]
    assert _rows(result) == rows


def test_sql_per_group_and_beside_other_aggregates(spark, df):
    grouped = spark.sql("SELECT g, percentile_approx(x, array()) AS p FROM t GROUP BY g ORDER BY g")
    assert _rows(grouped) == [("a", None), ("b", None)]
    beside = spark.sql("SELECT percentile(x, array()) AS p, count(*) AS n, percentile(x, array(0.5)) AS q FROM t")
    assert _rows(beside) == [(None, 3, [2.0])]


def test_sql_over_a_window_is_null_on_every_row(spark, df):
    result = spark.sql("SELECT percentile_approx(x, array()) OVER (PARTITION BY g) AS p FROM t")
    assert _rows(result) == [(None,), (None,), (None,)]
    result = spark.sql("SELECT percentile(x, array()) OVER (PARTITION BY g) AS p FROM t")
    assert _rows(result) == [(None,), (None,), (None,)]


def test_a_non_empty_array_still_answers(spark, df):
    result = spark.sql("SELECT percentile(x, array(0.5)) AS p, percentile_approx(x, array(0.5)) AS a FROM t")
    assert _rows(result) == [([2.0], [2])]


def test_dataframe_aggregates_of_an_empty_list(df, F):
    approx = df.select(F.percentile_approx("x", []))
    assert approx.dtypes == [("percentile_approx(x, array(), 10000)", "array<int>")]
    assert _rows(approx) == [(None,)]
    exact = df.select(F.percentile("x", []))
    assert exact.dtypes == [("percentile(x, array(), 1)", "array<double>")]
    assert _rows(exact) == [(None,)]
    assert _rows(df.groupBy("g").agg(F.percentile_approx("x", [])).orderBy("g")) == [("a", None), ("b", None)]


def test_dataframe_over_a_window_of_an_empty_list(df, F, W):
    w = W.partitionBy("g")
    approx = df.select(F.percentile_approx("x", []).over(w))
    assert approx.columns == [("percentile_approx(x, array(), 10000) OVER (PARTITION BY g ROWS BETWEEN UNBOUNDED "
                               "PRECEDING AND UNBOUNDED FOLLOWING)")]
    assert _rows(approx) == [(None,), (None,), (None,)]
    assert _rows(df.select(F.percentile("x", []).over(w))) == [(None,), (None,), (None,)]


def test_dataframe_non_empty_list_unchanged(df, F):
    assert _rows(df.select(F.percentile_approx("x", [0.5]))) == [([2],)]
    assert _rows(df.select(F.percentile("x", [0.5]))) == [([2.0],)]


def test_rewrite_marks_only_empty_percentage_arrays():
    import sqlglot

    from fabric_desktop import spark_aggregates
    tree = sqlglot.parse_one("SELECT percentile_approx(x, array()), percentile_approx(x, array(0.5)), "
                             "percentile(x, 0.5) FROM t", read="spark")
    written = spark_aggregates.spark_aggregate_results(tree).sql("duckdb")
    assert written.count("FILTER(WHERE FALSE)") == 1
