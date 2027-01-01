"""A lit() percentage in F.percentile_approx (WR-196): it stopped with sqlglot's "Cannot convert CAST(0.5 AS
DOUBLE)" before any query ran, where F.percentile read it. Both now read lit() and a number cast of it the same way
(_percentage_value), and refuse a column or an out-of-range value by name. Expected values and names are
Spark 4.0.1's on n = 1, 2, 4."""
import time

import pytest

from fabric_desktop import spark_compat
from tests.cpu_time import gc_paused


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
    return spark.createDataFrame([(1,), (2,), (4,)], "n int")


def _one(frame):
    return frame.columns[0], frame.collect()[0][0]


def test_percentile_approx_of_a_lit_percentage(df, F):
    assert _one(df.select(F.percentile_approx("n", F.lit(0.5)))) == ("percentile_approx(n, 0.5, 10000)", 2)
    assert _one(df.select(F.percentile_approx("n", F.lit(1)))) == ("percentile_approx(n, 1, 10000)", 4)


def test_percentile_approx_of_a_cast_lit(df, F):
    assert _one(df.select(F.percentile_approx("n", F.lit(0.5).cast("double")))) == (
        "percentile_approx(n, CAST(0.5 AS DOUBLE), 10000)", 2)


def test_percentile_and_median_read_the_same_literals(df, F):
    assert _one(df.select(F.percentile("n", F.lit(0.5))))[1] == 2.0
    assert _one(df.select(F.percentile("n", F.lit(0.5).cast("double"))))[1] == 2.0
    assert _one(df.select(F.median("n")))[1] == 2.0


def test_percentile_approx_numbers_and_lists_unchanged(df, F):
    assert _one(df.select(F.percentile_approx("n", 0.5))) == ("percentile_approx(n, 0.5, 10000)", 2)
    assert _one(df.select(F.percentile_approx("n", [0.25, 0.75])))[1] == [1, 4]


@pytest.mark.parametrize("make", [lambda F: F.lit(2.0), lambda F: F.lit(-0.1), lambda F: F.col("n"),
                                  lambda F: F.lit("0.5"), lambda F: F.lit(0.5).cast("string")])
def test_percentile_approx_refuses_a_column_or_out_of_range_lit(F, make):
    with pytest.raises(ValueError, match=r"percentile_approx\(\)'s percentage must be a number from 0.0 to 1.0"):
        F.percentile_approx("n", make(F))


class _Text(spark_compat.Column):
    """A Column whose DuckDB text is ``text``: only .expr is read."""

    def __init__(self, text):  # noqa: D107 - no DuckDB expression behind it
        self._text = text

    @property
    def expr(self):
        return self._text


def test_a_lit_cast_to_double_is_read_once_or_twice():
    assert spark_compat._percentage_value(_Text('CAST(CAST(0.5 AS "DOUBLE") AS DOUBLE)')) == 0.5
    assert spark_compat._percentage_value(_Text("CAST((\nCAST(0.5 AS DOUBLE)\n) AS DOUBLE)")) == 0.5


@pytest.mark.parametrize("text", ["CAST(" * 200 + "0.5" + ' AS "DOUBLE")' * 200, "CAST(" * 5000 + "0.5",
                                  'CAST(CAST(0.5 AS "DOUBLE") AS INTEGER)'])
def test_other_texts_are_not_a_constant(text):
    """At most 4 number casts are taken off; a deeper text, or a cast to another type, is refused by the range
    check with the text as it was."""
    assert spark_compat._percentage_value(_Text(text)) == text


def test_a_column_in_a_list_is_refused_as_in_pyspark(F):
    """PySpark's lit() of a list refuses a Column in it (COLUMN_IN_LIST, Spark 4.0.1), for both (WR-197)."""
    for fn in (F.percentile_approx, F.percentile):
        with pytest.raises(ValueError, match=r"list of percentages can't hold a column, as in PySpark"):
            fn("n", [F.lit(0.25), 0.75])


def test_long_text_is_read_in_linear_time(F):
    """A cast of a long expression isn't a constant; it is refused at once, not after quadratic backtracking (Security:
    50k spaces took 4 s through a (.*) regex)."""
    column = (F.lit(0.5).cast("double") + F.lit(" " * 50_000)).cast("real")
    with gc_paused():
        start = time.thread_time()
        with pytest.raises(ValueError, match="percentage must be a number"):
            F.percentile_approx("n", column)
        assert time.thread_time() - start < 0.1
    long = "CAST(( " + " " * 50_000 + "x) AS DOUBLE)"
    with gc_paused():
        start = time.thread_time()
        assert spark_compat._peel_number_cast(long) is not None
        assert spark_compat._percentage_value(_Text(long)) == long
        assert time.thread_time() - start < 0.1
