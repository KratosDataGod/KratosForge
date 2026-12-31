"""SFX-089: Snowflake's ARRAY functions take an ARRAY, and a VARIANT given to one is cast to ARRAY
(docs.snowflake.com, data-type-conversion: VARIANT to ARRAY is an implicit cast). So ARRAY_CONTAINS('vip'::VARIANT,
payload:tags) reads the tags array. DuckDB stopped with a binder error on the JSON (array_length(JSON)), and
ARRAY_SLICE(payload:tags, 0, 1) cut the JSON text to '['. A VARIANT holding something other than an array stops by
name (SFN-088), as Snowflake's cast fails. ARRAY_CONTAINS(1::VARIANT, payload:ids) finds the JSON 1: DuckDB compared
an INTEGER VARIANT with the UBIGINT one JSON gives, and found nothing."""

from __future__ import annotations

import time

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf
from tests.cpu_time import gc_paused

T = ("(SELECT PARSE_JSON('{\"tags\":[\"vip\",\"new\"],\"n\":[1,2.5,-3],\"o\":[{\"a\":1}],\"e\":[],"
     "\"obj\":{\"k\":1},\"s\":\"text\"}') v) t")


def _value(expr: str) -> object:
    translation = sf.translate(f"SELECT {expr} FROM {T}")
    assert translation.runnable, translation.first_refusal()
    con = duckdb.connect()
    snowflake_udf.register(con)
    return con.execute(translation.duckdb_sql).fetchall()[0][0]


@pytest.mark.parametrize("expr, want", [
    ("ARRAY_CONTAINS('vip'::VARIANT, v:tags)", True),
    ("ARRAY_CONTAINS('x'::VARIANT, v:tags)", False),
    ("ARRAY_CONTAINS(1::VARIANT, v:n)", True),
    ("ARRAY_CONTAINS(1, v:n)", True),
    ("ARRAY_CONTAINS(2.5::VARIANT, v:n)", True),
    ("ARRAY_CONTAINS(-3::VARIANT, v:n)", True),
    ("ARRAY_CONTAINS(4::VARIANT, v:n)", False),
    ("ARRAY_CONTAINS(1::VARIANT, v:n::ARRAY)", True),
    ("ARRAY_CONTAINS(v:tags[1], v:tags)", True),
    ("ARRAY_CONTAINS(PARSE_JSON('{\"a\":1}'), v:o)", True),
    ("ARRAY_CONTAINS('vip'::VARIANT, v:e)", False),
    ("ARRAY_CONTAINS('vip'::VARIANT, v:missing)", None),
    ("ARRAY_CONTAINS(2::VARIANT, PARSE_JSON('[1,2]'))", True),
    ("ARRAY_CONTAINS('vip'::VARIANT, t.v['tags'])", True),
    ("ARRAY_POSITION('new'::VARIANT, v:tags)", 1),
    ("ARRAY_POSITION(2.5::VARIANT, v:n)", 1),
    ("ARRAY_POSITION('x'::VARIANT, v:tags)", None),
    ("ARRAYS_OVERLAP(v:tags, ARRAY_CONSTRUCT('new'))", True),
    ("ARRAY_TO_STRING(v:tags, ',')", "vip,new"),
    ("ARRAY_SLICE(v:tags, 0, 1)::STRING", '["vip"]'),
    ("ARRAY_SIZE(ARRAY_DISTINCT(v:tags))", 2),
    ("ARRAY_EXCEPT(v:tags, ARRAY_CONSTRUCT('new'))::STRING", '["vip"]'),
    ("ARRAY_SIZE(ARRAY_APPEND(v:tags, 'x'))", 3),
    ("ARRAY_SIZE(ARRAY_CAT(v:tags, ARRAY_CONSTRUCT('x')))", 3),
    ("ARRAY_INTERSECTION(v:tags, ARRAY_CONSTRUCT('new'))::STRING", '["new"]'),
    ("ARRAY_MAX(v:n)::FLOAT", 2.5),
    ("ARRAY_SORT(v:tags)::STRING", '["new","vip"]'),
    ("ARRAY_SIZE(FILTER(v:tags, x -> x = 'vip'))", 1),
    ("ARRAY_SIZE(v:tags)", 2),
    ("ARRAY_SIZE(v:obj)", None),  # ARRAY_SIZE of a non-array is NULL, as before
])
def test_an_array_function_reads_a_variant_array(expr: str, want: object) -> None:
    assert _value(expr) == want


@pytest.mark.parametrize("expr", [
    "ARRAY_CONTAINS('vip'::VARIANT, v:obj)",
    "ARRAY_TO_STRING(v:s, ',')",
    "ARRAY_SLICE(v:o[0], 0, 1)",
])
def test_a_variant_that_isnt_an_array_stops_by_name(expr: str) -> None:
    with pytest.raises(duckdb.Error, match="SFN-088") as stopped:
        _value(expr)
    assert sf.stopped_by_name(stopped.value)


@pytest.mark.parametrize("expr, want", [
    ("ARRAY_CONTAINS('a'::VARIANT, ARRAY_CONSTRUCT('a', 'b'))", True),
    ("ARRAY_CONTAINS(2, ARRAY_CONSTRUCT(1, 2))", True),
    ("ARRAY_SLICE(ARRAY_CONSTRUCT(1, 2, 3), 0, 2)::STRING", "[1,2]"),
])
def test_an_array_that_isnt_a_variant_is_read_as_before(expr: str, want: object) -> None:
    assert _value(expr) == want


def test_nesting_grows_linearly() -> None:
    def nested(depth: int) -> str:
        expr = "v:tags"
        for _ in range(depth):
            expr = f"ARRAY_SLICE(PARSE_JSON(ARRAY_SLICE({expr}, 0, 9)::STRING), 0, 9)"
        return f"SELECT {expr} FROM t"
    sizes = [len(sf.translate(nested(d)).duckdb_sql) for d in range(2, 8)]
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) <= 1.2 * min(steps) + 40, sizes
    with gc_paused():
        started = time.thread_time()
        sf.translate(nested(10))
        assert time.thread_time() - started < 10


# Review of #4047: what each kind of VARIANT _plainly_variant reads, one case per branch, and the JSON null the
# SFN-088 guard lets through (Snowflake's cast of JSON null to ARRAY is NULL, not an error)
@pytest.mark.parametrize("expr, want", [
    ("ARRAY_CONTAINS(2::VARIANT, GET(PARSE_JSON('{\"a\":[1,2]}'), 'a'))", True),  # GET with a key
    ("ARRAY_SIZE(ARRAY_SLICE(GET(v, 'n'), 0, 2))", 2),
    ("ARRAY_CONTAINS(2::VARIANT, PARSE_JSON('[[1,2]]')[0])", True),  # [i] on a VARIANT
    ("ARRAY_POSITION(2::VARIANT, PARSE_JSON('{\"a\":{\"b\":[1,2]}}'):a['b'])", 1),
    ("ARRAY_CONTAINS(1::VARIANT, PARSE_JSON('null'))", None),
    ("ARRAY_SLICE(PARSE_JSON('null'), 0, 1)", None),
])
def test_each_kind_of_variant_is_read_as_an_array(expr, want) -> None:
    assert _value(expr) == want


def test_a_cast_to_variant_is_read_as_an_array() -> None:
    con = duckdb.connect()
    snowflake_udf.register(con)
    con.execute("""CREATE TABLE j AS SELECT '[1,2]'::JSON AS v""")
    translation = sf.translate("SELECT ARRAY_CONTAINS(2::VARIANT, v::VARIANT), ARRAY_SIZE(ARRAY_COMPACT(v::VARIANT)) "
                               "FROM j")
    assert translation.runnable, translation.first_refusal()
    assert con.execute(translation.duckdb_sql).fetchall() == [(True, 2)]
