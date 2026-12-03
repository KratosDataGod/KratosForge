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


def test_a_lambda_s_cast_is_duckdb_s_as_before(spark):
    # a lambda's variable isn't typed here: with no decimal inside, the cast is DuckDB's, as before WR-165
    assert spark.sql("SELECT transform(array(array(1, NULL)), v -> CAST(v AS STRING)) t").collect()[0][0] \
        == ["[1, NULL]"]


@pytest.mark.parametrize("text", [
    "list_transform(main.list_value(a), (lambda kf_text: CASE WHEN (x = ')') THEN 'a' ELSE 'b' END))[1]",
    "f(list_transform(main.list_value(\"a)\"), (lambda kf_text: kf_text))[1], 1)",
])
def test_the_cast_s_text_is_found_past_quotes(text):
    spans: list[str] = []
    out = spark_text_compare._frame_text_calls(text, spans)
    assert out.count("kf_frame_text(") == 1 and len(spans) == 1 and spans[0] in text
    assert out.replace(f"kf_frame_text({'a' if 'main.list_value(a)' in text else chr(34) + 'a)' + chr(34)}, 0)",
                       spans[0]) == text


def test_duckdb_2_s_text_of_the_cast_is_found():
    from sqlglot import parse_one
    statement = parse_one("SELECT (LIST_TRANSFORM([\"a\"], lambda kf_text: CAST(kf_text AS VARCHAR)))[1], "
                          "(LIST_TRANSFORM([a], lambda x: x))[1] FROM f", read="duckdb")
    found = spark_text_compare._frame_text_lambdas(statement)
    assert [value.sql() for _, value in found] == ['"a"']


def test_other_list_transforms_are_left_as_they_are():
    text = "list_transform(main.list_value(a), (lambda x: x))[1]"
    assert spark_text_compare._frame_text_calls(text, []) == text
