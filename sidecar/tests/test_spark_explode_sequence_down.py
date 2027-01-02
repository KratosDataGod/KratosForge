"""explode, explode_outer and posexplode of F.sequence(start, stop) count down when stop is below start, as
sequence alone does, and so does sequence written in F.expr or selectExpr text. Before WR-1058 the generator read
sequence's untyped form, which gave no rows for a row whose sequence counts down, and the F.expr form gave [] (and
typed an int sequence bigint). Expected answers were checked on Apache Spark 3.5.3 and 4.0.1."""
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
    return spark.createDataFrame([(1, 3), (2, -3), (3, 1), (4, None)], "id int, a int")


def _rows(frame):
    return sorted(tuple(r) for r in frame.collect())


def test_explode_counts_down(df, F):
    got = _rows(df.select("id", F.explode(F.sequence(F.lit(1), F.col("a")))))
    assert got == sorted([(1, 1), (1, 2), (1, 3), (2, 1), (2, 0), (2, -1), (2, -2), (2, -3), (3, 1)])


def test_explode_outer_counts_down_and_keeps_the_null_row(df, F):
    got = _rows(df.select("id", F.explode_outer(F.sequence(F.lit(1), F.col("a")))))
    assert got == sorted([(1, 1), (1, 2), (1, 3), (2, 1), (2, 0), (2, -1), (2, -2), (2, -3), (3, 1), (4, None)])


def test_posexplode_counts_down_with_its_positions(df, F):
    got = _rows(df.select("id", F.posexplode(F.sequence(F.col("a"), F.lit(0)))))
    assert got == [(1, 0, 3), (1, 1, 2), (1, 2, 1), (1, 3, 0), (2, 0, -3), (2, 1, -2), (2, 2, -1), (2, 3, 0),
                   (3, 0, 1), (3, 1, 0)]


def test_literal_bounds_count_down_for_every_row(df, F):
    got = _rows(df.select("id", F.explode(F.sequence(F.lit(2), F.lit(-1)))))
    assert got == [(i, v) for i in (1, 2, 3, 4) for v in (-1, 0, 1, 2)]


def test_an_explicit_step_still_counts(df, F):
    got = _rows(df.select("id", F.explode(F.sequence(F.col("a"), F.lit(-4), F.lit(-2)))))
    assert got == sorted([(1, 3), (1, 1), (1, -1), (1, -3), (2, -3), (3, 1), (3, -1), (3, -3)])


def test_select_expr_explode_counts_down(df):
    got = _rows(df.selectExpr("id", "explode(sequence(1, a))"))
    assert got == sorted([(1, 1), (1, 2), (1, 3), (2, 1), (2, 0), (2, -1), (2, -2), (2, -3), (3, 1)])


def test_select_expr_sequence_counts_down_with_spark_types(spark):
    df = spark.createDataFrame([(1, 3), (2, -3), (3, None)], "id int, a int")
    got = df.selectExpr("id", "sequence(1, a) AS s", "sequence(CAST(1 AS BIGINT), a) AS b")
    assert got.dtypes == [("id", "int"), ("s", "array<int>"), ("b", "array<bigint>")]
    assert _rows(got) == [(1, [1, 2, 3], [1, 2, 3]), (2, [1, 0, -1, -2, -3], [1, 0, -1, -2, -3]), (3, None, None)]


def test_f_expr_sequence_inside_a_lambda_function(spark, F):
    df = spark.createDataFrame([(1, 3), (2, -3), (3, None)], "id int, a int")
    got = df.select("id", F.expr("transform(sequence(1, a), v -> v * 2)").alias("t"))
    assert got.dtypes == [("id", "int"), ("t", "array<int>")]
    assert _rows(got) == [(1, [2, 4, 6]), (2, [2, 0, -2, -4, -6]), (3, None)]
