"""Spark's column names for F.percentile and F.percentile_approx with a list or an unusual number (WR-197): a list is
one literal array, array(0.25, 0.75), with percentile_approx's 10000 after it; an int stays an int (1) and a small
double is Java's (1.0E-5). Names and values are Spark 4.0.1's on n = 1, 2, 4."""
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
def df(spark):
    return spark.createDataFrame([(1,), (2,), (4,)], "n int")


def _one(frame):
    return frame.columns[0], frame.collect()[0][0]


@pytest.mark.parametrize(("args", "name", "value"), [
    (([0.25, 0.75],), "percentile_approx(n, array(0.25, 0.75), 10000)", [1, 4]),
    (((0.25, 0.75),), "percentile_approx(n, array(0.25, 0.75), 10000)", [1, 4]),
    (([0.5], 100), "percentile_approx(n, array(0.5), 100)", [2]),
    (([1, 0.5],), "percentile_approx(n, array(1, 0.5), 10000)", [4, 2]),
    (([1.0, 0.5],), "percentile_approx(n, array(1.0, 0.5), 10000)", [4, 2]),
    (([0.1, 1e-05],), "percentile_approx(n, array(0.1, 1.0E-5), 10000)", [1, 1]),
    ((0.5,), "percentile_approx(n, 0.5, 10000)", 2),
])
def test_percentile_approx_names(df, F, args, name, value):
    assert _one(df.select(F.percentile_approx("n", *args))) == (name, value)


@pytest.mark.parametrize(("percentage", "name", "value"), [
    ([1, 1e-05], "percentile(n, array(1, 1.0E-5), 1)", [4.0, 1.00002]),
    (1e-05, "percentile(n, 1.0E-5, 1)", 1.00002),
    ([0.25, 0.75], "percentile(n, array(0.25, 0.75), 1)", [1.5, 3.0]),
])
def test_percentile_names(df, F, percentage, name, value):
    assert _one(df.select(F.percentile("n", percentage))) == (name, value)


def test_a_lit_int_is_named_as_an_int(df, F):
    assert _one(df.select(F.percentile("n", F.lit(1)))) == ("percentile(n, 1, 1)", 4.0)
    assert _one(df.select(F.percentile_approx("n", F.lit(1)))) == ("percentile_approx(n, 1, 10000)", 4)
