"""Column.over(w) on a column whose DuckDB text wraps its aggregate (WR-195): F.collect_set and F.collect_list
(COALESCE(... FILTER (...), [])), and F.expr's cast to DOUBLE around median or percentile (list_transform with
kf_cast, or a CAST). OVER goes on the aggregate inside the wrapper, where appending it to the whole text was a
parser error. Expected values and names are Spark 4.0.1's on the rows below."""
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
    return spark.sql("SELECT * FROM VALUES ('a', 1, 1), ('a', 2, 2), ('a', 2, 3), ('a', NULL, 4), ('b', 7, 5) "
                     "AS t(g, x, k)")


WHOLE = "PARTITION BY g ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING"


def _column(frame):
    rows = frame.orderBy("k").collect()
    return frame.columns[-1], [r[-1] for r in rows]


def test_collect_set_over_a_partition(df, F, W):
    name, got = _column(df.select("k", F.collect_set("x").over(W.partitionBy("g"))))
    assert name == f"collect_set(x) OVER ({WHOLE})"
    assert [sorted(v) for v in got] == [[1, 2]] * 4 + [[7]]


def test_collect_set_over_a_rows_frame(df, F, W):
    name, got = _column(df.select("k", F.collect_set("x").over(W.partitionBy("g").orderBy("k").rowsBetween(-1, 0))))
    assert name == "collect_set(x) OVER (PARTITION BY g ORDER BY k ASC NULLS FIRST ROWS BETWEEN -1 FOLLOWING AND CURRENT ROW)"
    assert [sorted(v) for v in got] == [[1], [1, 2], [2], [2], [7]]


def test_collect_list_running_and_whole(df, F, W):
    _, whole = _column(df.select("k", F.collect_list("x").over(W.partitionBy("g"))))
    assert whole == [[1, 2, 2]] * 4 + [[7]]
    name, running = _column(df.select("k", F.collect_list("x").over(W.partitionBy("g").orderBy("k"))))
    assert name == ("collect_list(x) OVER (PARTITION BY g ORDER BY k ASC NULLS FIRST "
                    "RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)")
    assert running == [[1], [1, 2], [1, 2, 2], [1, 2, 2], [7]]


def test_expr_collect_set_over_a_partition(df, F, W):
    _, got = _column(df.select("k", F.expr("collect_set(x)").over(W.partitionBy("g"))))
    assert [sorted(v) for v in got] == [[1, 2]] * 4 + [[7]]


def test_expr_median_over_a_partition(df, F, W):
    name, got = _column(df.select("k", F.expr("median(x)").over(W.partitionBy("g"))))
    assert name == f"median(x) OVER ({WHOLE})"
    assert got == [2.0, 2.0, 2.0, 2.0, 7.0]


def test_expr_percentile_list_over_a_partition(df, F, W):
    name, got = _column(df.select("k", F.expr("percentile(x, array(0.1, 0.9))").over(W.partitionBy("g"))))
    assert name == f"percentile(x, array(0.1, 0.9), 1) OVER ({WHOLE})"
    assert got == [[1.2000000000000002, 2.0]] * 4 + [[7.0, 7.0]]


def test_bare_aggregates_still_take_over_at_the_end(df, F, W):
    _, got = _column(df.select("k", F.count("x").over(W.partitionBy("g"))))
    assert got == [3, 3, 3, 3, 1]


@pytest.mark.parametrize("text", ["sum(x)", "(sum(x) + 1)", "x", "COALESCE(x, 1)",
                                  "COALESCE(sum(x), sum(y))", "COALESCE(sum(x)", "COALESCE(sum(x), 0)",
                                  "COALESCE(list(x), main.list_value())", 'CAST(sum(x) AS VARCHAR)',
                                  'CAST(sum(x) AS "DOUBLE")', "COALESCE(list(x) FILTER (WHERE x > 0), 0)",
                                  "COALESCE(sum(x) FILTER (WHERE x > 0), [])", 'CAST(sum(x) AS "DOUBLE"[])',
                                  ("list_transform(main.list_value(sum(x)), (lambda kf_cast: "
                                   'CAST(kf_cast AS "DOUBLE")))[1]'),
                                  ("list_transform(main.list_value(median(x)), (lambda kf_cast: "
                                   "CAST(kf_cast AS VARCHAR)))[1]"),
                                  "(LIST_TRANSFORM([MEDIAN(x)], LAMBDA kf_cast : TRY_CAST(kf_cast AS DOUBLE)))[1]"])
def test_over_wrapped_leaves_other_text(text):
    assert spark_windows.over_wrapped(text, "PARTITION BY g") is None


def test_wrappers_the_notebook_wrote_are_not_moved(df, F, W):
    """Spark refuses these over a window (MISSING_GROUP_BY, Spark 3.5.3); OVER isn't moved inside them."""
    for column in (F.coalesce(F.sum("x"), F.lit(0)), F.sum("x").cast("string"), F.expr("coalesce(sum(x), 0)"),
                   F.expr("cast(sum(x) as string)"), F.expr("cast(median(x) as string)")):
        with pytest.raises(Exception):  # noqa: B017, PT011 - DuckDB's parser error, as on main
            df.select(column.over(W.partitionBy("g"))).collect()


def test_over_wrapped_reads_past_quoted_brackets():
    text = "COALESCE(list(x) FILTER (WHERE (x <> ')(')), main.list_value())"
    assert spark_windows.over_wrapped(text, "PARTITION BY g") == (
        "COALESCE(list(x) FILTER (WHERE (x <> ')(')) OVER (PARTITION BY g), main.list_value())")
    assert spark_windows.over_wrapped('CAST(quantile_cont(x, [0.5]) AS "DOUBLE"[])', "w") == (
        'CAST(quantile_cont(x, [0.5]) OVER (w) AS "DOUBLE"[])')
    for text in (("list_transform(main.list_value(median(x)), (lambda kf_cast: CASE WHEN f(')') THEN 1 "
                  'ELSE CAST(kf_cast AS "DOUBLE") END))[1]'),
                 "(LIST_TRANSFORM([MEDIAN(x)], LAMBDA kf_cast : CASE WHEN 1 THEN 1 ELSE CAST(kf_cast AS DOUBLE) END))[1]"):
        assert "MEDIAN(X) OVER (W)" in spark_windows.over_wrapped(text, "w").upper()
