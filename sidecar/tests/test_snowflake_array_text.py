"""SFX-088: Snowflake casts an ARRAY to text as its JSON (docs.snowflake.com, data-type-conversion: an ARRAY
or OBJECT cast to VARCHAR is serialized as JSON), so ARRAY_AGG(id)::STRING is [2,1] and SPLIT('a,b', ',')::STRING
is ["a","b"]. DuckDB wrote its own list text ([2, 1], [a, b]), a silent wrong answer. A VARIANT holding a string
cast to text is the string itself (TO_VARCHAR), so FLATTEN's VALUE::STRING of ["new","vip"] is new, not "new".
An array whose JSON text this PC can't be sure of (an SQL NULL, which Snowflake writes as undefined, decimals,
floats, timestamps, nested arrays) stops by name (SFN-087)."""

from __future__ import annotations

import time

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf
from tests.cpu_time import gc_paused

SETUP = """CREATE OR REPLACE TABLE orders (id INT, cust STRING, amt NUMBER(10,2), payload VARIANT);
INSERT INTO orders SELECT 1, 'a', 10.50, PARSE_JSON('{"ship":{"city":"Austin","zip":"78701"},"tags":["new","vip"]}');
INSERT INTO orders SELECT 2, 'a', 20.00, PARSE_JSON('{"ship":{"city":"Dallas"},"tags":[]}');
INSERT INTO orders SELECT 3, 'b', 5.25, PARSE_JSON('{"tags":[7, true, null, {"k":"v"}, [1, "x"], 1.5]}');
INSERT INTO orders SELECT 4, 'c', NULL, NULL;
"""


def _rows(code: str) -> list[tuple[object, ...]]:
    translation = sf.translate(SETUP + code)
    assert translation.runnable, translation.first_refusal()
    con = duckdb.connect()
    snowflake_udf.register(con)
    return con.execute(translation.duckdb_sql).fetchall()


@pytest.mark.parametrize("code, want", [
    ("SELECT cust, ARRAY_AGG(id) WITHIN GROUP (ORDER BY id DESC)::STRING FROM orders GROUP BY cust ORDER BY cust",
     [("a", "[2,1]"), ("b", "[3]"), ("c", "[4]")]),
    ("SELECT ARRAY_AGG(cust) WITHIN GROUP (ORDER BY id)::VARCHAR FROM orders", [('["a","a","b","c"]',)]),
    ("SELECT SPLIT('a,b,c', ',')::STRING", [('["a","b","c"]',)]),
    ("SELECT STRTOK_TO_ARRAY('a b')::STRING", [('["a","b"]',)]),
    ("SELECT TO_VARCHAR(SPLIT('a,b', ','))", [('["a","b"]',)]),
    ("SELECT CAST(SPLIT('a,b', ',') AS VARCHAR(20))", [('["a","b"]',)]),
    ("SELECT TRY_CAST(SPLIT('a,b', ',') AS STRING)", [('["a","b"]',)]),
    ("SELECT SPLIT('a,b', ',') || '!'", [('["a","b"]!',)]),
    ("SELECT CONCAT('tags: ', SPLIT('a,b', ','))", [('tags: ["a","b"]',)]),
    ("SELECT ARRAY_CONSTRUCT(1, 2)::STRING, ARRAY_CONSTRUCT(TRUE)::STRING, ARRAY_CONSTRUCT()::STRING",
     [("[1,2]", "[true]", "[]")]),
    ("SELECT ARRAY_CONSTRUCT('2024-01-01'::DATE)::STRING", [('["2024-01-01"]',)]),
    ("SELECT ARRAY_CONSTRUCT('a\"b')::STRING", [('["a\\"b"]',)]),
    ("SELECT ARRAY_CONSTRUCT(PARSE_JSON('{\"a\":1}'), 2)::STRING", [('[{"a":1},2]',)]),
    ("SELECT ARRAY_COMPACT(ARRAY_CONSTRUCT(1, NULL))::STRING", [("[1]",)]),
    ("SELECT SPLIT(NULL, ',')::STRING", [(None,)]),
])
def test_an_array_cast_to_text_is_its_json(code: str, want: list[tuple[object, ...]]) -> None:
    assert _rows(code) == want


@pytest.mark.parametrize("code, want", [
    (("SELECT o.id, f.index, f.value::STRING FROM orders o, TABLE(FLATTEN(o.payload:tags)) f WHERE o.id = 1 "
     "ORDER BY 1, 2"), [(1, 0, "new"), (1, 1, "vip")]),
    (("SELECT o.id, f.value::STRING FROM orders o, LATERAL FLATTEN(input => o.payload:tags, OUTER => TRUE) f "
     "WHERE o.id <> 3 ORDER BY 1, 2"), [(1, "new"), (1, "vip"), (2, None), (4, None)]),
    (("SELECT f.key, f.value::STRING FROM orders o, LATERAL FLATTEN(input => o.payload:ship) f WHERE o.id = 1 "
     "ORDER BY 1"), [("city", "Austin"), ("zip", "78701")]),
    # a number, boolean, JSON null, object, array and float, each as Snowflake's TO_VARCHAR writes it
    (("SELECT f.index, TO_VARCHAR(f.value) FROM orders o, LATERAL FLATTEN(input => o.payload:tags) f "
     "WHERE o.id = 3 ORDER BY 1"),
     [(0, "7"), (1, "true"), (2, None), (3, '{"k":"v"}'), (4, '[1,"x"]'), (5, "1.5")]),
    (("SELECT f.value::STRING || '!' FROM orders o, LATERAL FLATTEN(input => o.payload:tags) f WHERE o.id = 1 "
     "ORDER BY 1"), [("new!",), ("vip!",)]),
    ("SELECT COUNT(*) FROM orders o, LATERAL FLATTEN(input => o.payload:tags) f WHERE f.value::STRING = 'vip'",
     [(1,)]),
])
def test_a_flattened_string_cast_to_text_has_no_quotes(code: str, want: list[tuple[object, ...]]) -> None:
    assert _rows(code) == want


@pytest.mark.parametrize("code", [
    "SELECT ARRAY_CONSTRUCT(1, NULL)::STRING",  # Snowflake writes [1,undefined]
    "SELECT ARRAY_AGG(amt)::STRING FROM orders WHERE amt IS NOT NULL",  # decimals
    "SELECT ARRAY_CONSTRUCT(1.5::FLOAT)::STRING",
    "SELECT ARRAY_CONSTRUCT('2024-01-01 10:00:00'::TIMESTAMP_NTZ)::STRING",
    "SELECT TO_VARCHAR(ARRAY_CONSTRUCT(1, NULL))",
])
def test_an_array_whose_text_may_differ_stops_by_name(code: str) -> None:
    with pytest.raises(duckdb.Error, match="SFN-087") as stopped:
        _rows(code)
    assert sf.stopped_by_name(stopped.value)


@pytest.mark.parametrize("code, want", [
    ("SELECT 7::STRING, 1.5::FLOAT::STRING, TRUE::STRING", [("7", "1.5", "true")]),
    ("SELECT payload:ship.city::STRING FROM orders WHERE id = 1", [("Austin",)]),
    ("SELECT payload:tags::STRING FROM orders WHERE id = 1", [('["new","vip"]',)]),
    ("SELECT '2024-01-15 10:00:00'::TIMESTAMP_NTZ::STRING", [("2024-01-15 10:00:00.000",)]),
])
def test_other_values_cast_to_text_are_unchanged(code: str, want: list[tuple[object, ...]]) -> None:
    assert _rows(code) == want


def _nested(template: str, depth: int) -> str:
    expr = "SPLIT(a, ',')"
    for _ in range(depth):
        expr = template.replace("x", expr)
    return f"SELECT {expr} AS r FROM t"


@pytest.mark.parametrize("template", ["x::STRING", "TO_VARCHAR(x)", "(x || '!')", "CONCAT(x, '!')"])
def test_each_level_of_nesting_adds_about_the_same(template: str) -> None:
    sizes = [len(sf.translate(_nested(template, d)).duckdb_sql) for d in range(1, 9)]
    # a pair of levels adds the same, as TO_VARCHAR of TO_VARCHAR is read once at every other level
    steps = [b - a for a, b in zip(sizes, sizes[2:], strict=False)]
    assert max(steps) <= 1.2 * min(steps) + 40, sizes
    with gc_paused():
        started = time.thread_time()
        sf.translate(_nested(template, 24))
        assert time.thread_time() - started < 10


# Review of #4047: DuckDB 1.5.6's TO_JSON wrote a VARIANT number or boolean in a list as a JSON string
# (["1","2"]); a VARIANT holding an array was DuckDB's list text; ARRAY_DISTINCT's text was DuckDB's too
@pytest.mark.parametrize("code, want", [
    ("SELECT ARRAY_SLICE(PARSE_JSON('[1,2]'), 0, 2)::VARCHAR", "[1,2]"),
    ("SELECT ARRAY_SORT(PARSE_JSON('[3,1,2]'))::VARCHAR", "[1,2,3]"),
    ("SELECT ARRAY_COMPACT(PARSE_JSON('[3,null,true,\"x\"]'))::VARCHAR", '[3,true,"x"]'),
    ("SELECT ARRAY_CAT(PARSE_JSON('[1]'), PARSE_JSON('[false]'))::VARCHAR", "[1,false]"),
    ("SELECT ARRAY_CONSTRUCT(1::VARIANT, 2::VARIANT)::VARCHAR", "[1,2]"),
    ("SELECT ARRAY_CONSTRUCT(TRUE::VARIANT, 'a'::VARIANT, 1.5::VARIANT)::VARCHAR", '[true,"a",1.5]'),
    ("SELECT ARRAY_DISTINCT(ARRAY_CONSTRUCT(1, 2, 2))::VARCHAR", "[1,2]"),
    ("SELECT ARRAY_DISTINCT(ARRAY_CONSTRUCT('a', 'a'))::VARCHAR", '["a"]'),
    ("SELECT ARRAY_CONSTRUCT(1, 2)::VARIANT::VARCHAR", "[1,2]"),
    ("SELECT OBJECT_CONSTRUCT('k', 1)::VARIANT::VARCHAR", '{"k":1}'),
    ("SELECT 'x'::VARIANT::VARCHAR", "x"),
    ("SELECT 5::VARIANT::STRING", "5"),
])
def test_variant_arrays_and_rewritten_arrays_are_json_text(code, want) -> None:
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    con = duckdb.connect()
    snowflake_udf.register(con)
    assert con.execute(translation.duckdb_sql).fetchall() == [(want,)]


# Fifth's second review of #4047: TO_VARCHAR with no format, and a text cast inside an array that ARRAY_DISTINCT
# reads, gave DuckDB's list text ([a], [1, 2])
@pytest.mark.parametrize("code, want", [
    ("SELECT TO_VARCHAR(ARRAY_DISTINCT(ARRAY_CONSTRUCT('a', 'a')))", '["a"]'),
    ("SELECT TO_CHAR(ARRAY_DISTINCT(ARRAY_CONSTRUCT(1, 1)))", "[1]"),
    ("SELECT TO_VARCHAR(ARRAY_CONSTRUCT(1, 2)::VARIANT)", "[1,2]"),
    ("SELECT TO_VARCHAR(5::VARIANT)", "5"),
    ("SELECT ARRAY_DISTINCT(ARRAY_CONSTRUCT(ARRAY_DISTINCT(ARRAY_CONSTRUCT('a', 'a'))::VARCHAR))::VARCHAR",
     '["[\\"a\\"]"]'),
])
def test_to_varchar_and_casts_inside_arrays_are_json_text(code, want) -> None:
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    con = duckdb.connect()
    snowflake_udf.register(con)
    assert con.execute(translation.duckdb_sql).fetchall() == [(want,)]


# WR-1072 (mutation batch 854): an ARRAY column, a cast to ARRAY and an element that is itself an array, cast to
# text, gave DuckDB's list text ([1, a], [1, 2]), though || of the same column already wrote JSON
_ARRAYS = """CREATE TABLE t (arr ARRAY, flat ARRAY, v VARIANT, s VARCHAR, n NUMBER(10, 2));
INSERT INTO t SELECT ARRAY_CONSTRUCT(ARRAY_CONSTRUCT(1, 2), ARRAY_CONSTRUCT(3)), ARRAY_CONSTRUCT(1, 'a'),
PARSE_JSON('[[1,2],[3]]'), 'x', 1.5;
"""


@pytest.mark.parametrize("expression, want", [
    ("flat::VARCHAR", '[1,"a"]'),
    ("TO_VARCHAR(flat)", '[1,"a"]'),
    ("flat || ''", '[1,"a"]'),
    ("arr[0]::VARCHAR", "[1,2]"),
    ("v[0]::VARCHAR", "[1,2]"),
    ("PARSE_JSON('[1,\"a\"]')::ARRAY::VARCHAR", '[1,"a"]'),
    ("TO_VARCHAR(SPLIT('a,b', ',')::ARRAY)", '["a","b"]'),
    # an element that isn't an array, and other columns, keep their text
    ("flat[1]::VARCHAR", "a"),
    ("v[1][0]::VARCHAR", "3"),
    ("s::VARCHAR", "x"),
    ("n::VARCHAR", "1.50"),
    ("v::VARCHAR", "[[1,2],[3]]"),
])
def test_array_columns_casts_and_elements_are_json_text(expression: str, want: str) -> None:
    translation = sf.translate(_ARRAYS + f"SELECT {expression} FROM t")
    assert translation.runnable, translation.first_refusal()
    con = duckdb.connect()
    snowflake_udf.register(con)
    assert con.execute(translation.duckdb_sql).fetchall() == [(want,)]


def test_an_array_column_holding_an_sql_null_stops_by_name() -> None:
    # Snowflake writes it as undefined, as || of the column already stopped
    code = "CREATE TABLE t (a ARRAY); INSERT INTO t SELECT ARRAY_CONSTRUCT(1, NULL); SELECT a::VARCHAR FROM t"
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    con = duckdb.connect()
    snowflake_udf.register(con)
    with pytest.raises(duckdb.Error, match="SFN-087"):
        con.execute(translation.duckdb_sql).fetchall()
