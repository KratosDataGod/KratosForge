"""F functions DuckDB 1.5's Spark API (the version this app ships) answered wrong with no error, now written as the
Spark SQL call each one is (WR-1310): date_diff took its dates the wrong way round, concat_ws wrote an array's text (and gave NULL, not '', when every part is NULL), the array
functions dropped or mishandled NULL elements and array_union sorted, levenshtein counted bytes, and format_number
answered for negative places. negative and array_max, which DuckDB 1.5's API also answers wrong, are already
right on this PC and are pinned here too. Expected answers, names and types were checked on Apache Spark 3.5.3 and 4.0.1."""
import datetime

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
    return spark.createDataFrame([(1, datetime.date(2024, 1, 31), -2.5, "é", [3, 1, None], "x", 7),
                                  (2, None, None, None, None, None, None)],
                                 "id int, dt date, x double, s string, arr array<int>, t string, n int")


def _seen(df, *cols):
    got = df.select("id", *cols)
    return [tuple(r) for r in got.orderBy("id").collect()], got.dtypes[1:]


def test_negative(df, F):
    assert _seen(df, F.negative(F.lit(-2.5)), F.negative("x"), F.negative(F.col("n"))) == (
        [(1, 2.5, 2.5, -7), (2, 2.5, None, None)],
        [("negative(-2.5)", "double"), ("negative(x)", "double"), ("negative(n)", "int")])


def test_date_diff_takes_end_then_start(df, F):
    assert _seen(df, F.date_diff("dt", F.lit("2024-01-01")), F.datediff(F.col("dt"), F.lit("2024-03-01")),
                 F.date_diff(F.lit("2024-01-01"), "dt")) == (
        [(1, 30, -30, -30), (2, None, None, None)],
        [("date_diff(dt, 2024-01-01)", "int"), ("datediff(dt, 2024-03-01)", "int"), ("date_diff(2024-01-01, dt)", "int")])


def test_concat_ws_joins_array_elements_and_skips_nulls(df, F):
    rows, types = _seen(df, F.concat_ws("-", F.lit("a"), F.array(F.lit("p"), F.lit(None))), F.concat_ws(",", "s", "t"),
                        F.concat_ws("|", F.col("t"), F.array_compact(F.array(F.col("s"), F.col("t")))), F.concat_ws("-"))
    assert rows == [(1, "a-p", "é,x", "x|é|x", ""), (2, "a-p", "", "", "")]
    assert types == [("concat_ws(-, a, array(p, NULL))", "string"), ("concat_ws(,, s, t)", "string"),
                     ("concat_ws(|, t, array_compact(array(s, t)))", "string"), ("concat_ws(-)", "string")]


def test_spark_sql_concat_ws_of_only_nulls_is_empty_text(spark):
    spark.createDataFrame([(None, None)], "s string, t string").createOrReplaceTempView("v")
    assert spark.sql("SELECT concat_ws(',', s, t) AS c FROM v").collect()[0].c == ""


def test_array_distinct_keeps_a_null(df, F):
    assert _seen(df, F.array_distinct(F.array(F.lit(1), F.lit(None), F.lit(1))), F.array_distinct("arr")) == (
        [(1, [1, None], [3, 1, None]), (2, [1, None], None)],
        [("array_distinct(array(1, NULL, 1))", "array<int>"), ("array_distinct(arr)", "array<int>")])


def test_array_min_and_max_skip_nulls(df, F):
    assert _seen(df, F.array_min("arr"), F.array_max("arr"), F.array_min(F.array(F.lit("b"), F.lit("a")))) == (
        [(1, 1, 3, "a"), (2, None, None, "a")],
        [("array_min(arr)", "int"), ("array_max(arr)", "int"), ("array_min(array(b, a))", "string")])


def test_array_join(df, F):
    assert _seen(df, F.array_join("arr", "-"), F.array_join(F.array(F.lit(None).cast("string")), "-"),
                 F.array_join("arr", ",", "N")) == (
        [(1, "3-1", "", "3,1,N"), (2, None, "", None)],
        [("array_join(arr, -)", "string"), ("array_join(array(CAST(NULL AS STRING)), -)", "string"),
         ("array_join(arr, ,, N)", "string")])


def test_array_intersect_and_union_keep_nulls_in_first_seen_order(df, F):
    assert _seen(df, F.array_intersect("arr", F.array(F.lit(2), F.lit(None), F.lit(1))),
                 F.array_union("arr", F.array(F.lit(2), F.lit(1)))) == (
        [(1, [1, None], [3, 1, None, 2]), (2, None, None)],
        [("array_intersect(arr, array(2, NULL, 1))", "array<int>"), ("array_union(arr, array(2, 1))", "array<int>")])


def test_levenshtein_counts_characters(df, F):
    assert _seen(df, F.levenshtein(F.lit("é"), F.lit("e")), F.levenshtein("s", "t"),
                 F.levenshtein(F.lit("kitten"), F.lit("sitting"), 2)) == (
        [(1, 1, 1, -1), (2, 1, None, -1)],
        [("levenshtein(é, e)", "int"), ("levenshtein(s, t)", "int"), ("levenshtein(kitten, sitting, 2)", "int")])


def test_format_number_with_negative_places_is_null_text(df, F, spark):
    assert _seen(df, F.format_number(F.lit(1234567.891), -1), F.format_number("x", 2), F.format_number(F.col("n"), 0)) == (
        [(1, None, "-2.50", "7"), (2, None, None, None)],
        [("format_number(1234567.891, -1)", "string"), ("format_number(x, 2)", "string"),
         ("format_number(n, 0)", "string")])
    assert spark.sql("SELECT format_number(1.5, -1) AS f").dtypes == [("f", "string")]
