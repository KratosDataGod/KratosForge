"""df.groupBy(...).pivot(column) gives a column for NULL pivot values (named null, first), as Spark does, and a
cell with no rows is NULL, so a count there is NULL, not 0; a values list holding None matches NULL too. Before
WR-1057 the NULL column was left out (its rows' values went nowhere) and empty count cells were 0. An array result
(collect_list) keeps [] in an empty cell, as in Spark. Expected answers were checked on Apache Spark 3.5.3 and 4.0.1."""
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
def t(spark):
    return spark.createDataFrame([(1, "x", 10), (2, "x", None), (3, "y", 7), (4, None, 7), (5, "y", -3), (6, "z", 10)],
                                 "id int, g string, a int")


def _rows(frame):
    return sorted((tuple(r) for r in frame.collect()), key=str)


def test_found_values_include_null_first(t):
    got = t.groupBy("id").pivot("g").sum("a")
    assert got.columns == ["id", "null", "x", "y", "z"]
    assert _rows(got) == [(1, None, 10, None, None), (2, None, None, None, None), (3, None, None, 7, None),
                          (4, 7, None, None, None), (5, None, None, -3, None), (6, None, None, None, 10)]


def test_count_of_an_empty_cell_is_null(t, F):
    got = t.groupBy("g").pivot("a", [7, 99]).agg(F.count("id"))
    assert got.dtypes == [("g", "string"), ("7", "bigint"), ("99", "bigint")]
    assert _rows(got) == [("x", None, None), ("y", 1, None), ("z", None, None), (None, 1, None)]


def test_grouped_count_with_found_values(t):
    got = t.groupBy("g").pivot("a").count()
    assert got.columns == ["g", "null", "-3", "7", "10"]
    assert _rows(got) == [("x", 1, None, None, 1), ("y", None, 1, 1, None), ("z", None, None, None, 1),
                          (None, None, None, 1, None)]


def test_several_aggregates(t, F):
    got = t.groupBy("g").pivot("a", [7, 10]).agg(F.count("id").alias("n"), F.sum("id").alias("s"))
    assert got.columns == ["g", "7_n", "7_s", "10_n", "10_s"]
    assert _rows(got) == [("x", None, None, 1, 1), ("y", 1, 3, None, None), ("z", None, None, 1, 6),
                          (None, 1, 4, None, None)]


def test_no_grouping_columns(t, F):
    got = t.groupBy().pivot("g").agg(F.count("a"))
    assert got.columns == ["null", "x", "y", "z"]
    assert _rows(got) == [(1, 1, 2, 1)]


def test_count_distinct_and_first(t, F):
    assert _rows(t.groupBy("a").pivot("g", ["x", "y"]).agg(F.countDistinct("id"))) == [
        (-3, None, 1), (10, 1, None), (7, None, 1), (None, 1, None)]
    got = t.groupBy("a").pivot("g").agg(F.first("id"))
    assert got.columns == ["a", "null", "x", "y", "z"]
    assert _rows(got) == [(-3, None, None, 5, None), (10, None, 1, None, 6), (7, 4, None, 3, None),
                          (None, None, 2, None, None)]


def test_a_values_list_with_none_matches_null(t, F):
    got = t.groupBy("a").pivot("g", [None, "x"]).agg(F.count("id"))
    assert got.columns == ["a", "null", "x"]
    assert _rows(got) == [(-3, None, None), (10, None, 1), (7, 1, None), (None, None, 1)]


def test_beside_collect_list_a_count_stays_zero(spark, F):
    # Spark 3.5.3: beside an aggregate that gives an array, an empty cell's count is 0, not NULL (WR-1158)
    df = spark.createDataFrame([(1, "a", 2), (1, "b", 3), (2, "a", 4), (2, None, 5)], "g int, k string, v int")
    got = df.groupBy("g").pivot("k").agg(F.count("v"), F.collect_list("v")).orderBy("g")
    assert got.columns == ["g", "null_count(v)", "null_collect_list(v)", "a_count(v)", "a_collect_list(v)",
                           "b_count(v)", "b_collect_list(v)"]
    assert [tuple(r) for r in got.collect()] == [(1, 0, [], 1, [2], 1, [3]), (2, 1, [5], 1, [4], 0, [])]
    beside_sum = df.groupBy("g").pivot("k").agg(F.count("v"), F.sum("v")).orderBy("g")
    assert [tuple(r) for r in beside_sum.collect()] == [(1, None, None, 1, 2, 1, 3), (2, 1, 5, 1, 4, None, None)]


def test_collect_list_and_collect_set_alone(spark, F):
    # an aggregate with a FILTER of its own takes the pivot value's too (a parser error before); Spark 3.5.3
    df = spark.createDataFrame([(1, "a", 2), (1, "b", 3), (2, "a", 4), (2, None, 5)], "g int, k string, v int")
    got = df.groupBy("g").pivot("k").agg(F.collect_list("v")).orderBy("g")
    assert got.columns == ["g", "null", "a", "b"]
    assert [tuple(r) for r in got.collect()] == [(1, [], [2], [3]), (2, [5], [4], [])]
    sets = df.groupBy("g").pivot("k", ["a", "b"]).agg(F.collect_set("v")).orderBy("g")
    assert [tuple(r) for r in sets.collect()] == [(1, [2], [3]), (2, [4], [])]


def test_an_aggregates_own_filter_is_kept(spark, F):
    # collect_list leaves out a NULL v (its own FILTER) and takes the pivot value's FILTER too; Spark 3.5.3, 4.0.1
    df = spark.createDataFrame([(1, "a", 2), (1, "b", 3), (2, "a", 4), (2, None, 5), (2, "a", None)],
                               "g int, k string, v int")
    got = df.groupBy("g").pivot("k").agg(F.collect_list("v")).orderBy("g")
    assert [tuple(r) for r in got.collect()] == [(1, [], [2], [3]), (2, [5], [4], [])]


def test_an_expression_of_a_filtered_and_a_bare_aggregate(spark, F):
    # each aggregate inside the expression is over the pivot value's rows, the bare count(v) too; Spark 3.5.3, 4.0.1
    df = spark.createDataFrame([(1, "a", 2), (1, "b", 3), (2, "a", 4), (2, None, 5), (2, "a", None)],
                               "g int, k string, v int")
    got = df.groupBy("g").pivot("k").agg(F.size(F.collect_list("v")) + F.count("v")).orderBy("g")
    assert got.columns == ["g", "null", "a", "b"]
    assert [tuple(r) for r in got.collect()] == [(1, None, 2, 2), (2, 2, 2, None)]


def test_any_value_inside_an_expression(spark, F):
    # sqlglot reads DuckDB's any_value as any_value IGNORE NULLS, which the checked writer refuses outside a
    # window; DuckDB's any_value ignores NULLs anyway, so the pivot drops the wrapper (WR-1317); Spark 4.0.1
    df = spark.createDataFrame([(1, "a", 2), (1, "b", 3), (2, "a", 4), (2, "b", None)], "g int, k string, v int")
    got = df.groupBy("g").pivot("k").agg(F.size(F.collect_list("v")) * 10 + F.any_value("v")).orderBy("g")
    assert got.columns == ["g", "a", "b"]
    assert [tuple(r) for r in got.collect()] == [(1, 12, 13), (2, 14, None)]
