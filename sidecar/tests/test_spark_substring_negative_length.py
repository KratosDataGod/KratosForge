"""F.substring and Column.substr with a negative length take nothing, as Spark does: substring('abcdef', 2, -1) is
''. Before WR-1313 DuckDB counted back from the position ('a'). Expected answers were checked on Apache Spark 3.5.3
and 4.0.1 (4.0.1 names Column.substr's column substr(...), 3.5.3 substring(...), which this PC keeps)."""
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


def test_f_substring(spark, F):
    df = spark.createDataFrame([("abcdef",), (None,), ("",)], "s string")
    cases = [(2, -1), (1, -5), (0, -1), (-2, -1), (3, 0), (2, 2), (-3, 2), (0, 2), (10, -1)]
    got = df.select(*[F.substring("s", p, n) for p, n in cases])
    assert got.columns == [f"substring(s, {p}, {n})" for p, n in cases]
    assert [tuple(r) for r in got.collect()] == [("", "", "", "", "", "bc", "de", "ab", ""), (None,) * 9, ("",) * 9]


def test_column_substr_with_ints(spark, F):
    df = spark.createDataFrame([("abcdef",)], "s string")
    assert [tuple(r) for r in df.select(F.col("s").substr(2, -1), F.col("s").substr(-3, 2)).collect()] == [("", "de")]


def test_column_substr_with_columns(spark, F):
    df = spark.createDataFrame([("abcdef", 2, -1), ("abcdef", 2, None), ("abcdef", None, 2), ("abcdef", -2, -5),
                                ("abc", 1, 2)], "s string, p int, l int")
    assert [r[0] for r in df.select(F.col("s").substr(F.col("p"), F.col("l"))).collect()] == ["", None, None, "", "ab"]
