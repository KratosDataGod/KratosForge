"""SFX-095 (WR-1049): Snowflake casts a VARIANT given to a string function to VARCHAR (docs.snowflake.com,
sql-reference/data-type-conversion), so UPPER(v:name) of "pine" is PINE. Here DuckDB read the JSON text, quotes and
all: UPPER gave "PINE", LENGTH 6, REPLACE kept the quotes, and INITCAP of FLATTEN's VALUE stopped with a parser
error. INITCAP of a computed value now reads it once, so nesting grows linearly."""

from __future__ import annotations

import time

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf
from tests.cpu_time import gc_paused


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    snowflake_udf.register(con)
    con.execute("""CREATE TABLE t AS SELECT '{"a":"pine tree","n":5,"z":null,"o":{"k":"Q"}}'::JSON AS v,
                   'hello wORLD' AS s""")
    return con


def _one(con: duckdb.DuckDBPyConnection, code: str) -> tuple[object, ...]:
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    rows = con.execute(translation.duckdb_sql).fetchall()
    assert len(rows) == 1
    return rows[0]


@pytest.mark.parametrize("call, want", [
    ("UPPER(v:a)", "PINE TREE"), ("LOWER(v:o:k)", "q"), ("INITCAP(v:a)", "Pine Tree"), ("LENGTH(v:a)", 9),
    ("TRIM(v:a, 'pe')", "ine tr"), ("SUBSTR(v:a, 1, 4)", "pine"), ("REPLACE(v:a, 'p', 'P')", "Pine tree"),
    ("LEFT(v:a, 2)", "pi"), ("RIGHT(v:a, 2)", "ee"), ("SPLIT_PART(v:a, ' ', 2)", "tree"),
    ("STARTSWITH(v:a, 'pi')", True), ("ENDSWITH(v:a, 'ee')", True), ("CONTAINS(v:a, 'e t')", True),
    ("POSITION('t', v:a)", 6), ("LPAD(v:a, 11, '*')", "**pine tree"), ("REGEXP_LIKE(v:a, 'p.*e')", True),
    ("REGEXP_REPLACE(v:a, 'e+', 'E')", "pinE trE"), ("REPEAT(v:n, 2)", "55"), ("REVERSE(v:a)", "eert enip"),
    ("ASCII(v:a)", 112), ("TRANSLATE(v:a, 'pe', 'PE')", "PinE trEE"), ("LENGTH(v:n)", 1),
    ("UPPER(v:z)", None), ("UPPER(v:missing)", None), ("UPPER(v:o)", '{"K":"Q"}'),
    ("UPPER(PARSE_JSON('\"x\"'))", "X"), ("LENGTH(TO_VARIANT('xy'))", 2),
])
def test_a_variant_is_its_text(con, call, want) -> None:
    assert _one(con, f"SELECT {call} FROM t") == (want,)


def test_flatten_values_are_their_text(con) -> None:
    got = _one(con, "SELECT LISTAGG(UPPER(f.value), ',') WITHIN GROUP (ORDER BY f.index), "
                    "SUM(LENGTH(f.value)), MAX(INITCAP(f.value)) "
                    "FROM TABLE(FLATTEN(INPUT => PARSE_JSON('[\"ab cd\", 7, true]'))) f")
    assert got == ("AB CD,7,TRUE", 10, "True")
    assert _one(con, "SELECT UPPER(value) FROM TABLE(FLATTEN(INPUT => PARSE_JSON('[\"q\"]')))") == ("Q",)
    got = _one(con, "SELECT UPPER(x.this) FROM t, LATERAL FLATTEN(input => t.v:o) x")
    assert got == ('{"K":"Q"}',)


def test_text_and_a_table_column_are_as_before(con) -> None:
    assert _one(con, "SELECT UPPER(s), INITCAP(s), LENGTH(s), UPPER('abc') FROM t") == \
        ("HELLO WORLD", "Hello World", 11, "ABC")
    # a table's column whose type the statement doesn't show is read as it is (SFD-009 labels v['a'] there)
    assert sf.translate("SELECT UPPER(v) FROM t").duckdb_sql == "SELECT UPPER(v) FROM t"


def test_initcap_of_a_cast_and_its_delimiters(con) -> None:
    # INITCAP(v::string) stopped with a parser error from sqlglot's INITCAP, which reads its argument's SQL again
    assert _one(con, "SELECT INITCAP(v:a::string), INITCAP(UPPER(s), ' '), INITCAP(s || '-x') FROM t") == \
        ("Pine Tree", "Hello World", "Hello World-X")


def test_nested_initcap_grows_linearly(con) -> None:
    def nested(n: int) -> str:
        return "SELECT " + "INITCAP(" * n + "UPPER(s)" + ")" * n + " FROM t"
    sizes = {n: len(sf.translate(nested(n)).duckdb_sql) for n in (1, 2, 4, 8)}
    step = sizes[2] - sizes[1]
    assert sizes[4] - sizes[2] <= 2 * step + 32 and sizes[8] - sizes[4] <= 4 * step + 64
    assert _one(con, nested(3)) == ("Hello World",)
    with gc_paused():
        start = time.thread_time()
        sf.translate(nested(32))
        assert time.thread_time() - start < 5
