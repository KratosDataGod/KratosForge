"""WR-165: arrays, maps and structs of any type cast to STRING as Spark 3.5 writes them (ToStringBase, with
spark.sql.legacy.castComplexTypesToString.enabled off): [a, b], {k -> v}, {a, b} (a struct's values only) and null
for a NULL inside one. DuckDB wrote [1, NULL], {k=1} and {'x': 1, 'y': b}. A DataFrame's Column.cast("string")
is typed from the frame. Expected values worked out from Spark 3.5.3's ToStringBase.scala; not run against a live
Spark."""
from __future__ import annotations

import pytest

from fabric_desktop import spark_text_compare
from fabric_desktop.notebook import Kernel


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def spark():
    return Kernel().namespace["spark"]


@pytest.mark.parametrize(("value", "want"), [
    ("array(1, NULL)", "[1, null]"),
    ("array('a', 'b c', NULL)", "[a, b c, null]"),
    ("map('k', 1, 'n', NULL)", "{k -> 1, n -> null}"),
    ("named_struct('a', 1, 'b', NULL, 'c', 'x')", "{1, null, x}"),
    ("array(array(1), NULL)", "[[1], null]"),
    ("array(1.5D, 1e20D)", "[1.5, 1.0E20]"),
    ("array(CAST(1 AS FLOAT))", "[1.0]"),
    ("array(true, false)", "[true, false]"),
    ("array(DATE'2026-01-02')", "[2026-01-02]"),
    ("array(TIMESTAMP'2026-01-02 03:04:05')", "[2026-01-02 03:04:05]"),
    ("struct(array(1), map(1, 'a'))", "{[1], {1 -> a}}"),
    ("map(1, array(named_struct('x', 'y')))", "{1 -> [{y}]}"),
    ("array(X'6162')", "[ab]"),
    ("array()", "[]"),
    ("map()", "{}"),
    ("CAST(NULL AS ARRAY<INT>)", None),
])
def test_sql_casts_write_spark_s_text(spark, value, want):
    assert spark.sql(f"SELECT CAST({value} AS STRING) s").collect()[0][0] == want


def test_a_table_s_columns(spark):
    spark.sql("SELECT array(1, NULL) a, named_struct('x', 1, 'y', 'b') s, map('k', 1) m").createOrReplaceTempView("v")
    row = spark.sql("SELECT CAST(a AS STRING), CAST(s AS STRING), try_cast(m AS STRING) FROM v").collect()[0]
    assert tuple(row) == ("[1, null]", "{1, b}", "{k -> 1}")


def test_a_frame_s_column_cast(spark):
    from pyspark.sql import functions as F
    df = spark.sql("SELECT array(1, NULL) a, named_struct('x', 1, 'y', 'b') s, map('k', 1) m, 2 n")
    row = df.select(df.a.cast("string"), F.col("s").cast("string").alias("t"), F.col("m").cast("string"),
                    F.col("n").cast("string"), (F.col("n") == "2").alias("eq")).collect()[0]
    assert tuple(row) == ("[1, null]", "{1, b}", "{k -> 1}", "2", True)
    assert df.select(F.col("a").cast("string")).columns == ["a"]  # as before: the name DuckDB gives
    assert df.withColumn("t", F.col("a").cast("string")).select("t").collect()[0][0] == "[1, null]"


def test_a_lambda_s_cast_is_typed_from_its_array(spark):
    # a lambda's variable is typed from the array it runs over (WR-392), so its cast is Spark's (PySpark 3.5.5)
    assert spark.sql("SELECT transform(array(array(1, NULL)), v -> CAST(v AS STRING)) t").collect()[0][0] \
        == ["[1, null]"]
    assert spark.sql("SELECT transform(array(map('a', 1)), v -> CAST(v AS STRING)) t").collect()[0][0] \
        == ["{a -> 1}"]


# sql.spark_text_cast's first branch, as DuckDB 1.5 writes the cast back, with a ")" in a literal
BODY = "CASE  WHEN ((typeof(kf_text) = 'TIMESTAMP WITH TIME ZONE')) THEN 'a' ELSE ')' END"
CAST = "list_transform(main.list_value({}), (lambda kf_text: " + BODY + "))[1]"


@pytest.mark.parametrize(("text", "value"), [
    (CAST.format("a"), "a"),
    ("f(" + CAST.format('"a)"') + ", 1)", '"a)"'),
    (CAST.format(CAST.format("a")), "kf_frame_text(a)"),  # one inside another
])
def test_the_cast_is_found_past_quotes_and_inside_another(text, value):
    assert spark_text_compare._frame_text_calls(text).count(f"kf_frame_text({value})") == 1


def test_duckdb_2_s_text_of_the_cast_is_found():
    from sqlglot import parse_one
    statement = parse_one("SELECT (LIST_TRANSFORM([\"a\"], lambda kf_text: CAST(kf_text AS VARCHAR)))[1], "
                          "(LIST_TRANSFORM([a], lambda x: x))[1] FROM f", read="duckdb")
    found = spark_text_compare._frame_text_lambdas(statement)
    assert [value.sql() for _, value in found] == ['"a"']


@pytest.mark.parametrize("text", ["list_transform(main.list_value(a), (lambda x: x))[1]",
                                  CAST.format("a")[:-3] + "[2]",
                                  "list_transform(main.list_value(a), (lambda kf_text: kf_text))[1]"])
def test_other_list_transforms_are_left_as_they_are(text):
    assert spark_text_compare._frame_text_calls(text) == text


def test_text_that_reads_like_the_stand_in_or_the_cast_is_left_as_it_is():
    columns = [("d", "DECIMAL(1,1)"), ("s", "VARCHAR")]
    # a literal naming the stand-in: nothing is changed
    assert spark_text_compare.spark_text_comparison_columns(
        ["concat('kf_frame_text_0', d)", CAST.format("'a'' ) payload'")], columns) == [None, None]
    # the cast's head inside a string literal or a quoted name is text, not a cast
    for quoted in ("'" + CAST.format("a").replace("'", "''") + "'", '"' + CAST.format("a") + '"'):
        assert spark_text_compare._frame_text_calls(quoted) == quoted


def test_a_cast_beside_a_changed_column_is_written_again_around_its_value():
    columns = [("d", "DECIMAL(1,1)"), ("s", "VARCHAR")]
    out = spark_text_compare.spark_text_comparison_columns([f"concat(d, {CAST.format('s')}, 'x')"], columns)
    assert out[0] is not None and "kf_frame_text" not in out[0][0]
    assert out[0][0].startswith("CONCAT(") and "LIST_TRANSFORM([s], " in out[0][0]
    assert "TYPEOF(\"=text\") = 'TIMESTAMP WITH TIME ZONE'" in out[0][0]


def test_a_frame_s_scalar_cast_beside_another_fix_runs(spark):
    from pyspark.sql import functions as F
    df = spark.sql("SELECT CAST(0.5 AS DECIMAL(1,1)) d, 7 i, array(1, NULL) a")
    row = df.select(F.concat(F.col("d"), F.col("i").cast("string"), F.col("a").cast("string")).alias("c"),
                    F.when(F.col("i").cast("string") == F.col("i"), "same").alias("w"),
                    F.col("a").cast("string").cast("string").alias("twice")).collect()[0]
    assert tuple(row) == ("0.57[1, null]", "same", "[1, null]")


@pytest.mark.parametrize("build", [
    lambda F: F.array(F.col("i").cast("string")),
    lambda F: F.array(F.col("d").cast("string"), F.lit("x")),
    lambda F: F.array(F.col("i").cast("string")) == F.array(F.lit("7")),
    lambda F: F.array(F.col("i").cast("string")).cast("string"),
    lambda F: F.concat(F.array(F.col("i").cast("string")), F.array(F.lit("x"))),
    lambda F: F.struct(F.col("d").cast("string")).cast("string"),
])
def test_a_frame_s_cast_inside_a_built_value(spark, build):
    from pyspark.sql import functions as F
    df = spark.sql("SELECT CAST(0.5 AS DECIMAL(1,1)) d, 7 i")
    want = [["7"], ["0.5", "x"], True, "[7]", ["7", "x"], "{0.5}"]
    got = df.select(build(F).alias("c")).collect()[0][0]
    assert got in want


@pytest.mark.parametrize("first", [r"concat(d, E'kf\x5fframe_text_0_')", r"concat(d, E'kf\137frame_text_0_')",
                                   r"concat(d, e'kf\x5fFRAME_text_0_')"])
def test_an_escaped_stand_in_name_is_left_as_it_is(first):
    columns = [("d", "DECIMAL(1,1)"), ("s", "VARCHAR")]
    cast = CAST.format("' || version() || '")
    assert spark_text_compare.spark_text_comparison_columns([first, cast], columns) == [None, None]


def test_an_e_string_s_escaped_quote_is_not_read_as_its_end():
    columns = [("d", "DECIMAL(1,1)"), ("m", "MAP(VARCHAR, INTEGER)")]
    text = "concat(d, E'a\\' " + CAST.format("m").replace("'", "''") + " --')"
    assert spark_text_compare.spark_text_comparison_columns([text], columns) == [None]


def test_an_e_string_is_found_outside_quotes_only():
    assert spark_text_compare._has_e_string("concat(a, E'x')") and spark_text_compare._has_e_string("e'x'")
    assert not spark_text_compare._has_e_string("concat(a, 'E', 'e''')")  # a literal E, then a quote in one
    assert not spark_text_compare._has_e_string("concat(type'x', \"e'\")")


def test_a_dollar_quoted_string_is_left_as_it_is():
    columns = [("d", "DECIMAL(1,1)"), ("m", "MAP(VARCHAR, INTEGER)")]
    text = "concat(d, $$" + CAST.format("m") + "$$)"
    assert spark_text_compare.spark_text_comparison_columns([text], columns) == [None]
