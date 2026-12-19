"""The DataFrame API's windows checked as Spark checks them, as spark.sql's already were (WR-376): F.count_if(...)
.over(w) runs (WR-926: OVER went after its CAST, a parser error); a frame that starts at the current or a following
row and ends before it, rowsBetween(0, -1) or rangeBetween(1, 0), is empty, so an aggregate over it is NULL (a count
0), where DuckDB stopped on it (WR-927); and a frame whose bounds are the wrong way round, rowsBetween(-1, -2), is
refused, where it answered NULL (WR-928). Expected rows and names are Spark 3.5.3's (4.0.1 gives the same) on the
rows below; a RANGE frame with offsets keeps DuckDB's name (WindowSpec names only ROWS frames as Spark does)."""
import pytest

from fabric_desktop import spark_windows

DATA = [(1, "a", 1), (2, "a", 5), (3, "b", 2), (4, "b", None), (5, "b", 7)]


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture(scope="module")
def ns():
    from fabric_desktop.notebook import Kernel
    namespace = Kernel().namespace
    exec("from pyspark.sql import functions as F, Window as W", namespace)  # noqa: S102 - a fixed import
    return namespace


@pytest.fixture(scope="module")
def df(ns):
    return ns["spark"].createDataFrame(DATA, "id int, g string, x int")


# (case, column, Spark's name or None for a RANGE frame's, Spark's values by id)
ANSWERED = [
    ('count_if_partition', "F.count_if(F.col('x') > 1).over(W.partitionBy('g'))",
     'count_if((x > 1)) OVER (PARTITION BY g ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)',
     [1, 1, 2, 2, 2]),
    ('count_if_ordered', "F.count_if(F.col('x') > 1).over(W.partitionBy('g').orderBy('id'))",
     'count_if((x > 1)) OVER (PARTITION BY g ORDER BY id ASC NULLS FIRST RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)',
     [0, 1, 1, 1, 2]),
    ('count_if_empty_frame', "F.count_if(F.col('x') > 1).over(W.orderBy('id').rowsBetween(0, -1))",
     'count_if((x > 1)) OVER (ORDER BY id ASC NULLS FIRST ROWS BETWEEN CURRENT ROW AND -1 FOLLOWING)',
     [0, 0, 0, 0, 0]),
    ('count_if_sliding', "F.count_if(F.col('x') > 1).over(W.orderBy('id').rowsBetween(-1, 0))",
     'count_if((x > 1)) OVER (ORDER BY id ASC NULLS FIRST ROWS BETWEEN -1 FOLLOWING AND CURRENT ROW)',
     [0, 1, 2, 1, 1]),
    ('rows_current_then_preceding', "F.sum('x').over(W.orderBy('id').rowsBetween(0, -1))",
     'sum(x) OVER (ORDER BY id ASC NULLS FIRST ROWS BETWEEN CURRENT ROW AND -1 FOLLOWING)',
     [None, None, None, None, None]),
    ('rows_following_then_current', "F.sum('x').over(W.orderBy('id').rowsBetween(1, 0))",
     'sum(x) OVER (ORDER BY id ASC NULLS FIRST ROWS BETWEEN 1 FOLLOWING AND CURRENT ROW)',
     [None, None, None, None, None]),
    ('range_current_then_preceding', "F.sum('x').over(W.orderBy('id').rangeBetween(0, -1))",
     None,
     [None, None, None, None, None]),
    ('range_following_then_current', "F.count('x').over(W.orderBy('id').rangeBetween(1, 0))",
     None,
     [0, 0, 0, 0, 0]),
    ('rows_ok', "F.sum('x').over(W.orderBy('id').rowsBetween(-1, 1))",
     'sum(x) OVER (ORDER BY id ASC NULLS FIRST ROWS BETWEEN -1 FOLLOWING AND 1 FOLLOWING)',
     [6, 8, 7, 9, 7]),
    ('rows_same_preceding', "F.sum('x').over(W.orderBy('id').rowsBetween(-1, -1))",
     'sum(x) OVER (ORDER BY id ASC NULLS FIRST ROWS BETWEEN -1 FOLLOWING AND -1 FOLLOWING)',
     [None, 1, 5, 2, None]),
]

# (case, column, the reason Spark gives)
REFUSED = [
    ('rows_following_and_preceding', "F.max('x').over(W.partitionBy('g').orderBy('id').rowsBetween(2, -1))", 'SPECIFIED_WINDOW_FRAME_WRONG_COMPARISON'),
    ('rows_both_preceding_reversed', "F.sum('x').over(W.orderBy('id').rowsBetween(-1, -2))", 'SPECIFIED_WINDOW_FRAME_WRONG_COMPARISON'),
    ('rows_both_following_reversed', "F.sum('x').over(W.orderBy('id').rowsBetween(3, 1))", 'SPECIFIED_WINDOW_FRAME_WRONG_COMPARISON'),
    ('range_both_preceding_reversed', "F.sum('x').over(W.orderBy('id').rangeBetween(-1, -2))", 'SPECIFIED_WINDOW_FRAME_WRONG_COMPARISON'),
    ('rows_unbounded_following_first', "F.sum('x').over(W.orderBy('id').rowsBetween(W.unboundedFollowing, 0))", 'UNBOUNDED FOLLOWING'),
]


@pytest.mark.parametrize(("case", "column", "name", "values"), ANSWERED, ids=[c[0] for c in ANSWERED])
def test_answered_as_spark_does(ns, df, case, column, name, values):
    out = df.select("id", eval(column, ns)).orderBy("id")  # noqa: S307 - a fixed case above
    assert [r[1] for r in out.collect()] == values
    if name is not None:
        assert out.columns[-1] == name


@pytest.mark.parametrize(("case", "column", "reason"), REFUSED, ids=[c[0] for c in REFUSED])
def test_refused_as_spark_does(ns, df, case, column, reason):
    with pytest.raises(ValueError, match="so nothing ran") as stopped:
        df.select("id", eval(column, ns)).collect()  # noqa: S307 - a fixed case above
    assert reason in str(stopped.value)


def test_checked_frame_rewrites_only_an_empty_frame():
    assert spark_windows.checked_frame("ROWS BETWEEN 1 PRECEDING AND 1 FOLLOWING") == \
        "ROWS BETWEEN 1 PRECEDING AND 1 FOLLOWING"
    assert spark_windows.checked_frame("ROWS BETWEEN CURRENT ROW AND 1 PRECEDING") == \
        "ROWS BETWEEN 0 PRECEDING AND 1 PRECEDING"
    assert spark_windows.checked_frame("RANGE BETWEEN 1 FOLLOWING AND CURRENT ROW") == \
        "RANGE BETWEEN 1 FOLLOWING AND 0 FOLLOWING"
    with pytest.raises(ValueError, match="starts at 1 PRECEDING and ends at 2 PRECEDING"):
        spark_windows.checked_frame("ROWS BETWEEN 1 PRECEDING AND 2 PRECEDING")


def test_a_user_coalesce_around_count_if_is_not_moved(ns, df):
    """Only F.count_if's own wrapper takes OVER inside it: F.coalesce(F.count_if(...), F.lit(0)).over(w) is the
    user's own expression, which Spark refuses over a window too ([MISSING_GROUP_BY]), and so does this engine
    now, by Spark's name rather than DuckDB's parser error (WR-934)."""
    F, W = ns["F"], ns["W"]
    with pytest.raises(ValueError, match=r"\[MISSING_GROUP_BY\]"):
        df.select(F.coalesce(F.count_if(F.col("x") > 1), F.lit(0)).over(W.partitionBy("g"))).collect()



@pytest.mark.parametrize("text", [
    "CAST(COALESCE(count_if((x > 1)), 0) AS BIGINT)",  # DuckDB 1.5
    'CAST(coalesce(count_if(("x" > 1)), 0) AS BIGINT)',  # DuckDB 2.0
])
def test_count_ifs_own_wrapper_takes_over_inside(text):
    assert spark_windows.over_wrapped(text, "PARTITION BY g") == text.replace("), 0)", ") OVER (PARTITION BY g), 0)", 1)


@pytest.mark.parametrize("text", [
    "CAST(COALESCE(sum(x), 0) AS BIGINT)",  # another aggregate in the same shape
    "CAST(COALESCE(count_if((x > 1)), 7) AS BIGINT)",  # another fallback
    "CAST(COALESCE(count_if((x > 1)), 0) AS INTEGER)",  # another type
])
def test_a_user_cast_coalesce_shaped_like_count_ifs_is_not_moved(text):
    """F.count_if's wrapper is matched by its call and its whole tail (Fifth's mutants): a user's own
    CAST(COALESCE(sum(x), 0) AS BIGINT), or count_if with another fallback or type, keeps its old text over a
    window, which DuckDB refuses as Spark does (MISSING_GROUP_BY)."""
    assert spark_windows.over_wrapped(text, "PARTITION BY g") is None
