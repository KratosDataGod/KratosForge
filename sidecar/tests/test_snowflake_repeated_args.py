"""WR-1073: DuckDB's writer spells SPLIT(x, s) out as CASE WHEN s IS NULL ... [x] ... STR_SPLIT(x, s), and
ARRAY_CONTAINS(v, a) as a CASE that names the array three times and the value twice. Nested, the SQL doubled or
tripled with each level (ARRAY_CONTAINS 8 deep was 503 KB), and so did the column name taken from it. The
arguments that aren't plain columns or constants are now worked out once, and the name writes each call as itself."""

from __future__ import annotations

import time

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf
from tests.cpu_time import gc_paused

_FORMS = [
    "SPLIT({}, ',')[0]::VARCHAR",
    "TO_VARCHAR(SPLIT({}, ','))",
    "SPLIT('a,b', SPLIT({}, ',')[0]::VARCHAR)[0]::VARCHAR",  # the separator nested
    "ARRAY_CONTAINS({}::VARIANT, ARRAY_CONSTRUCT(1))::VARCHAR",
    "ARRAY_CONTAINS(1::VARIANT, PARSE_JSON({}::VARCHAR))::VARCHAR",
    "ARRAY_CONTAINS('a'::VARIANT, SPLIT({}, ','))::VARCHAR",
    # WR-1162 (fuzz round 7): && and an ARRAY_LENGTH/LIST_COUNT check of each array, 357 KB at depth 8
    "ARRAYS_OVERLAP(ARRAY_CONSTRUCT({}), ARRAY_CONSTRUCT(TRUE))",
]


def _nested(form: str, depth: int) -> str:
    inner = "s"
    for _ in range(depth):
        inner = form.format(inner)
    return f"SELECT {inner} FROM t"


def _size(form: str, depth: int) -> int:
    translation = sf.translate(_nested(form, depth))
    assert translation.runnable, translation.first_refusal()
    return len(translation.duckdb_sql)


@pytest.mark.parametrize("form", _FORMS)
def test_the_sql_grows_linearly_with_nesting(form: str) -> None:
    four, eight, sixteen = _size(form, 4), _size(form, 8), _size(form, 16)
    assert sixteen - eight <= 2 * (eight - four) + 200  # a level costs the same at any depth
    assert sixteen < 40_000  # ARRAY_CONTAINS 8 deep was 503 KB, SPLIT 12 deep 328 KB


@pytest.mark.parametrize("form", _FORMS)
def test_the_time_to_rewrite_grows_linearly_with_nesting(form: str) -> None:
    # As in test_snowflake_array_nesting: 8 rewrites a sample, so depth 4 spans several of Windows' 15.6 ms
    # thread_time ticks. Linear growth takes 4 to 6 times as long at four times the depth; doubling at each
    # level took 2 to the 12th times as long. The 0.1 s added covers a loaded runner's noise.
    def took(depth: int) -> float:
        code = _nested(form, depth)
        with gc_paused():
            start = time.thread_time()
            for _ in range(8):
                sf.translate(code)
            return time.thread_time() - start
    four, sixteen = min(took(4) for _ in range(2)), min(took(16) for _ in range(2))
    assert sixteen < 8 * four + 0.1


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    snowflake_udf.register(con)
    con.execute("CREATE TABLE t (n INTEGER, s VARCHAR, sep VARCHAR)")
    con.execute("INSERT INTO t VALUES (1, 'a,b', ','), (2, NULL, ','), (3, 'a,b', NULL), (4, 'a,b', '')")
    return con


@pytest.mark.parametrize("code, want", [
    ("SELECT SPLIT(UPPER(s), sep) FROM t ORDER BY n", [["A", "B"], None, None, ["A,B"]]),
    ("SELECT SPLIT(UPPER(s), LOWER(sep)) FROM t ORDER BY n", [["A", "B"], None, None, ["A,B"]]),
    ("SELECT SPLIT(SPLIT(s, sep)[0]::VARCHAR, 'a') FROM t ORDER BY n", [["", ""], None, None, ["", ",b"]]),
    ("SELECT ARRAY_CONTAINS('B'::VARIANT, SPLIT(UPPER(s), ',')) FROM t ORDER BY n", [True, None, True, True]),
    ("SELECT ARRAY_CONTAINS(UPPER('a')::VARIANT, SPLIT(UPPER(s), ',')) FROM t ORDER BY n",
     [True, None, True, True]),
    ("SELECT ARRAY_CONTAINS(NULL::VARIANT, SPLIT(UPPER(s), ',')) FROM t ORDER BY n", [None, None, None, None]),
    # values worked out once sit outside the lambda, where DuckDB takes a subquery or an aggregate
    ("SELECT ARRAY_CONTAINS('a'::VARIANT, (SELECT ARRAY_AGG(s) FROM t WHERE n = 1)) FROM t WHERE n = 1", [False]),
    ("SELECT ARRAY_CONTAINS(MAX(s)::VARIANT, ARRAY_AGG(s)) FROM t", [True]),
    ("SELECT SPLIT(MAX(s), ',') FROM t", [["a", "b"]]),
])
def test_nested_calls_answer_as_before(con, code, want) -> None:
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    assert [row[0] for row in con.execute(translation.duckdb_sql).fetchall()] == want


def test_a_column_named_by_nested_calls_grows_linearly(con) -> None:
    # Unnamed, the column takes DuckDB's name, its SQL text (SFD-001), which tripled with each level before
    def name(depth: int) -> str:
        inner = "s"
        for _ in range(depth):
            inner = f"ARRAY_CONTAINS('a'::VARIANT, SPLIT({inner}, ','))::VARCHAR"
        translation = sf.translate(f"SELECT {inner} FROM t")
        assert translation.runnable, translation.first_refusal()
        (named,) = [d[0] for d in con.execute(translation.duckdb_sql).description]
        return named
    two, four, eight = len(name(2)), len(name(4)), len(name(8))
    assert eight - four <= 2 * (four - two) + 200


# WR-1162 (fuzz round 7): with one side a VARIANT array, ARRAYS_OVERLAP compared an INTEGER with a JSON number and
# answered FALSE, as ARRAY_CONTAINS did before SFX-089; the other side is now made VARIANT through JSON too
@pytest.mark.parametrize("expression, want", [
    ("ARRAYS_OVERLAP(PARSE_JSON('[1,2]'), ARRAY_CONSTRUCT(2, 3))", True),
    ("ARRAYS_OVERLAP(ARRAY_CONSTRUCT(1), PARSE_JSON('[1]'))", True),
    ("ARRAYS_OVERLAP(PARSE_JSON('{\"t\":[1,2]}'):t, ARRAY_CONSTRUCT(2))", True),
    ("ARRAYS_OVERLAP(PARSE_JSON('[\"a\"]'), ARRAY_CONSTRUCT('a'))", True),
    ("ARRAYS_OVERLAP(PARSE_JSON('[1,2]'), ARRAY_CONSTRUCT(5))", False),
    ("ARRAYS_OVERLAP(PARSE_JSON('[1]'), PARSE_JSON('[1]'))", True),
    ("ARRAYS_OVERLAP(ARRAY_CONSTRUCT(1, NULL), ARRAY_CONSTRUCT(NULL))", True),
    ("ARRAYS_OVERLAP(ARRAY_CONSTRUCT(1), ARRAY_CONSTRUCT(2))", False),
])
def test_arrays_overlap_with_a_variant_array_finds_numbers(expression: str, want: bool) -> None:
    translation = sf.translate(f"SELECT {expression}")
    assert translation.runnable, translation.first_refusal()
    con = duckdb.connect()
    snowflake_udf.register(con)
    assert con.execute(translation.duckdb_sql).fetchall() == [(want,)]
