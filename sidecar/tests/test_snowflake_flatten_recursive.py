"""SFX-001 (WR-1047): FLATTEN's RECURSIVE and MODE arguments (docs.snowflake.com, sql-reference/functions/flatten)
were refused here. RECURSIVE => TRUE gives a row for every value at every level, with its parent as THIS and its
PATH from the input; MODE => 'OBJECT' or 'ARRAY' flattens only that kind of value. RECURSIVE with a narrower
MODE stays refused, by name (SFN-091)."""

from __future__ import annotations

import time

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf
from tests.cpu_time import gc_paused

_DOC = '{"a":1, "b":[77,88], "c": {"d":"X"}}'


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    snowflake_udf.register(con)
    con.execute("""CREATE TABLE t AS SELECT * FROM (VALUES (1, '{"a":1,"b":[77,88],"c":{"d":"X"}}'::JSON),
                   (2, '[1,[2,3]]'::JSON), (3, '5'::JSON), (4, '{"x":{"b":[1,[2]]}}'::JSON),
                   (5, '[]'::JSON)) AS v(id, v)""")
    return con


def _run(con: duckdb.DuckDBPyConnection, code: str) -> list[tuple[object, ...]]:
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    return con.execute(translation.duckdb_sql).fetchall()


def test_snowflakes_recursive_example(con) -> None:
    # Snowflake's reference, "recursive => true": every value at every level, THIS its parent
    got = _run(con, "SELECT f.key, f.path, f.index, f.value::STRING, f.this::STRING "
                    f"FROM TABLE(FLATTEN(INPUT => PARSE_JSON('{_DOC}'), RECURSIVE => TRUE)) f ORDER BY f.path")
    whole = '{"a":1,"b":[77,88],"c":{"d":"X"}}'
    assert got == [("a", "a", None, "1", whole), ("b", "b", None, "[77,88]", whole),
                   (None, "b[0]", 0, "77", "[77,88]"), (None, "b[1]", 1, "88", "[77,88]"),
                   ("c", "c", None, '{"d":"X"}', whole), ("d", "c.d", None, "X", '{"d":"X"}')]


def test_recursive_false_is_one_level(con) -> None:
    got = _run(con, f"SELECT f.path FROM TABLE(FLATTEN(INPUT => PARSE_JSON('{_DOC}'), RECURSIVE => FALSE)) f "
                    "ORDER BY 1")
    assert got == [("a",), ("b",), ("c",)]


def test_recursive_over_a_column_with_outer(con) -> None:
    got = _run(con, "SELECT t.id, f.path, f.index FROM t, LATERAL FLATTEN(input => t.v, recursive => true, "
                    "outer => true) f WHERE t.id IN (2, 3, 5) ORDER BY t.id, f.path")
    # arrays in arrays: [1][0]; a scalar and an empty array give OUTER's one row
    assert got == [(2, "[0]", 0), (2, "[1]", 1), (2, "[1][0]", 0), (2, "[1][1]", 1), (3, "", None), (5, "", None)]


def test_recursive_without_outer_skips_what_has_nothing(con) -> None:
    got = _run(con, "SELECT DISTINCT t.id FROM t, LATERAL FLATTEN(input => t.v, recursive => true) f ORDER BY 1")
    assert got == [(1,), (2,), (4,)]


def test_recursive_under_a_path(con) -> None:
    got = _run(con, "SELECT f.path, f.this::STRING FROM t, LATERAL FLATTEN(input => t.v, path => 'x', "
                    "recursive => true) f ORDER BY 1")
    assert got == [("x.b", '{"b":[1,[2]]}'), ("x.b[0]", "[1,[2]]"), ("x.b[1]", "[1,[2]]"), ("x.b[1][0]", "[2]")]


def test_recursive_values_read_as_variants(con) -> None:
    got = _run(con, "SELECT f.value::STRING FROM TABLE(FLATTEN(INPUT => PARSE_JSON('{\"a\":[\"p\",{\"q\":\"r\"}]}'), "
                    "RECURSIVE => TRUE)) f WHERE IS_VARCHAR(f.value) ORDER BY 1")
    assert got == [("p",), ("r",)]


@pytest.mark.parametrize("mode, want", [
    ("ARRAY", [(2, "[0]"), (2, "[1]")]),
    ("array", [(2, "[0]"), (2, "[1]")]),
    ("OBJECT", [(1, "a"), (1, "b"), (1, "c"), (4, "x")]),
    ("BOTH", [(1, "a"), (1, "b"), (1, "c"), (2, "[0]"), (2, "[1]"), (4, "x")]),
])
def test_mode_flattens_only_that_kind(con, mode, want) -> None:
    assert _run(con, f"SELECT t.id, f.path FROM t, LATERAL FLATTEN(input => t.v, mode => '{mode}') f "
                     "ORDER BY 1, 2") == want


def test_mode_with_outer_gives_the_other_kind_one_row(con) -> None:
    got = _run(con, "SELECT t.id, f.path, f.this::STRING FROM t, LATERAL FLATTEN(input => t.v, mode => 'OBJECT', "
                    "outer => true) f WHERE t.id IN (2, 3) ORDER BY 1")
    assert got == [(2, "", "[1,[2,3]]"), (3, "", "5")]


def test_recursive_with_a_narrower_mode_is_refused_by_name() -> None:
    t = sf.translate(f"SELECT * FROM TABLE(FLATTEN(INPUT => PARSE_JSON('{_DOC}'), RECURSIVE => TRUE, "
                     "MODE => 'ARRAY'))")
    assert not t.runnable and t.statements[0].notes[0].id == "SFN-091"
    assert "IS_ARRAY" in t.first_refusal()


@pytest.mark.parametrize("args", ["RECURSIVE => 1", "RECURSIVE => x", "MODE => 'LIST'", "MODE => m"])
def test_arguments_not_written_as_snowflake_takes_them_are_refused(args) -> None:
    t = sf.translate(f"SELECT * FROM TABLE(FLATTEN(INPUT => PARSE_JSON('[1]'), {args}))")
    assert not t.runnable and t.statements[0].notes[0].id == "SFX-001"


def test_seq_is_still_refused() -> None:
    t = sf.translate("SELECT f.seq FROM t, LATERAL FLATTEN(input => t.v, recursive => true) f")
    assert not t.runnable and t.statements[0].notes[0].id == "SFX-001"


def _chained(n: int) -> str:
    joins = "".join(f", LATERAL FLATTEN(input => f{i - 1}.value, recursive => true) f{i}" for i in range(1, n))
    return f"SELECT f{n - 1}.path FROM t, LATERAL FLATTEN(input => t.v, recursive => true) f0{joins}"


def test_the_rewrite_grows_linearly_with_chained_flattens(con) -> None:
    sizes = {n: len(sf.translate(_chained(n)).duckdb_sql) for n in (2, 4, 8, 16)}
    step = sizes[4] - sizes[2]
    assert sizes[8] - sizes[4] <= 2 * step + 64 and sizes[16] - sizes[8] <= 4 * step + 128
    # {"x":{"b":[1,[2]]}}: the third FLATTEN reads [1,[2]] (3 rows) and [2] twice (1 row each)
    assert _run(con, _chained(3) + " WHERE t.id = 4 ORDER BY 1") == [("[0]",), ("[0]",), ("[0]",), ("[1]",), ("[1][0]",)]
    with gc_paused():
        start = time.thread_time()
        sf.translate(_chained(32))
        assert time.thread_time() - start < 5
