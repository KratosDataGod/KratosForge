"""An aggregate with a FILTER clause over a window is refused, as Spark 3.5.3 and 4.0.1 stop on it ("Window
aggregate function with filter predicate is not supported yet"); DuckDB ran it (WR-1050). The FILTERs this engine
writes itself (collect_list's, first(x, True)'s, count_if's) still run over a window, and a FILTER with no OVER, or
inside an aggregate that a window wraps, runs as in Spark. Expected answers were checked on both Spark versions."""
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
    frame = spark.sql("SELECT * FROM VALUES ('a', 1), ('a', 2), ('b', 7) AS t(g, x)")
    frame.createOrReplaceTempView("t")
    return frame


REFUSED = (r"\(\) has a FILTER clause over a window, so nothing ran\. Spark stops on it too \(\"Window aggregate "
           r"function with filter predicate is not supported yet\"\)\.")


def _rows(frame):
    return sorted(tuple(r) for r in frame.collect())


@pytest.mark.parametrize(("query", "name"), [
    ("SELECT sum(x) FILTER (WHERE x > 1) OVER (PARTITION BY g) FROM t", "sum"),
    ("SELECT count(*) FILTER (WHERE x > 1) OVER () FROM t", "count"),
    ("SELECT collect_list(x) FILTER (WHERE x > 1) OVER (PARTITION BY g ORDER BY x) FROM t", "collect_list"),
    ("SELECT sum(x) FILTER (WHERE x > 1) OVER w FROM t WINDOW w AS (PARTITION BY g)", "sum"),
    ("SELECT median(x) FILTER (WHERE x > 1) OVER (PARTITION BY g) FROM t", "median"),
    ("SELECT * FROM (SELECT avg(x) FILTER (WHERE x > 0) OVER (PARTITION BY g) AS a FROM t)", "avg"),
    ("SELECT g FROM t QUALIFY max(x) FILTER (WHERE x > 1) OVER (PARTITION BY g) > 1", "max"),
])
def test_sql_filter_over_a_window_is_refused(spark, df, query, name):
    with pytest.raises(Exception, match=rf"^{name}{REFUSED}"):
        spark.sql(query).collect()


@pytest.mark.parametrize(("query", "rows"), [
    ("SELECT sum(x) FILTER (WHERE x > 1) FROM t", [(9,)]),
    ("SELECT g, sum(x) FILTER (WHERE x > 1), sum(sum(x)) OVER () FROM t GROUP BY g", [("a", 2, 10), ("b", 7, 10)]),
    ("SELECT sum(sum(x) FILTER (WHERE x > 1)) OVER () FROM t GROUP BY g", [(9,), (9,)]),
    ("SELECT sum(CASE WHEN x > 1 THEN x END) OVER (PARTITION BY g) FROM t", [(2,), (2,), (7,)]),  # what it suggests
    ("SELECT first(x) IGNORE NULLS OVER (PARTITION BY g) FROM t", [(1,), (1,), (7,)]),
    ("SELECT collect_list(x) OVER (PARTITION BY g) FROM t", [([1, 2],), ([1, 2],), ([7],)]),
    ("SELECT count_if(x > 1) OVER (PARTITION BY g) FROM t", [(1,), (1,), (1,)]),
])
def test_sql_other_filters_and_windows_run_as_in_spark(spark, df, query, rows):
    assert _rows(spark.sql(query)) == rows


def test_dataframe_expr_with_filter_over_a_window_is_refused(df, F, W):
    with pytest.raises(ValueError, match=rf"^sum{REFUSED}"):
        df.select(F.expr("sum(x) FILTER (WHERE x > 1)").over(W.partitionBy("g")))
    with pytest.raises(Exception, match=rf"^sum{REFUSED}"):
        df.selectExpr("sum(x) FILTER (WHERE x > 1) OVER (PARTITION BY g)").collect()
    for aliased in (F.expr("sum(x) FILTER (WHERE x > 1) AS s"), F.expr("sum(x) FILTER (WHERE x > 1)").alias("s"),
                    F.expr("sum(x) FILTER (WHERE x > 1)").name("s")):  # Spark stops on these too (Parallel)
        with pytest.raises(ValueError, match=rf"^sum{REFUSED}"):
            df.select(aliased.over(W.partitionBy("g")))


def test_dataframe_expr_with_filter_runs_without_a_window(df, F):
    assert _rows(df.select(F.expr("sum(x) FILTER (WHERE x > 1)"))) == [(9,)]
    assert _rows(df.agg(F.expr("sum(x) FILTER (WHERE x > 1)"))) == [(9,)]
    assert _rows(df.select(F.expr("sum(x) FILTER (WHERE x > 1)").alias("s"))) == [(9,)]
    assert _rows(df.select(F.expr("sum(x) FILTER (WHERE x > 1) AS s"))) == [(9,)]


def test_the_engines_own_filters_still_run_over_a_window(df, F, W):
    w = W.partitionBy("g")
    assert _rows(df.select(F.collect_list("x").over(w))) == [([1, 2],), ([1, 2],), ([7],)]
    assert _rows(df.select(F.first("x", True).over(w))) == [(1,), (1,), (7,)]
    assert _rows(df.select(F.count_if(F.col("x") > 1).over(w))) == [(1,), (1,), (1,)]
    assert _rows(df.select(F.percentile_approx("x", [0.5]).over(w))) == [([1],), ([1],), ([7],)]


def test_the_message_names_the_aggregate_under_ignore_nulls():
    import sqlglot
    first = sqlglot.parse_one("first(x)", read="spark")
    filtered = sqlglot.exp.Filter(this=sqlglot.exp.IgnoreNulls(this=first),
                                  expression=sqlglot.exp.Where(this=sqlglot.exp.true()))
    assert spark_windows.filtered_window(filtered).startswith("first() has a FILTER clause over a window")
