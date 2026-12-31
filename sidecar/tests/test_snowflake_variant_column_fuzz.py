"""Fuzz round 6 on VARIANT and ARRAY columns of a table the session made. WR-1077: ARRAY_SORT of a VARIANT column
was LIST_SORT of a VARIANT, which crashed DuckDB 1.5.6 and stopped DuckDB 2.0; such a column is now cast to ARRAY
as a VARIANT path is (SFX-089). WR-1075: v[n] with an index that isn't a number literal read an ARRAY column from 1
(n = 0 gave NULL), and stopped on a VARIANT column; GET(v, n) with a negative n counted from the end. Snowflake
reads from 0 and gives NULL for a negative index. WR-1076: ARRAY_SORT, ARRAY_MIN and ARRAY_MAX of a VARIANT array
ordered by DuckDB's bytes ([-1, 0, 7, 1] sorted to [0, 1, 7, -1]); they now order by value, and an array that mixes
types stops by name (SFN-092)."""

from __future__ import annotations

import time

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf
from tests.cpu_time import gc_paused

_SETUP = """CREATE TABLE t (k INT, a ARRAY, w VARIANT, s ARRAY, b ARRAY, m ARRAY, n INT);
INSERT INTO t SELECT 1, ARRAY_CONSTRUCT(-1, 0, 7, 1), PARSE_JSON('[3,-1,2.5]'), ARRAY_CONSTRUCT('b', 'a', 'c'),
ARRAY_CONSTRUCT(3, NULL, -2), ARRAY_CONSTRUCT(1, 'a'), 0;
CREATE TABLE u (k INT, a ARRAY, w VARIANT, n INT);
INSERT INTO u SELECT 1, ARRAY_CONSTRUCT(10, 20, 30), PARSE_JSON('[10,20,30]'), 0;
INSERT INTO u SELECT 2, ARRAY_CONSTRUCT(10, 20, 30), PARSE_JSON('[10,20,30]'), 1;
INSERT INTO u SELECT 3, ARRAY_CONSTRUCT(10, 20, 30), PARSE_JSON('[10,20,30]'), -1;
CREATE TABLE o (k INT, w VARIANT, n INT, key VARCHAR);
INSERT INTO o SELECT 1, PARSE_JSON('{"a": [10, 20, 30], "b.c": 1}'), 1, 'a';
INSERT INTO o SELECT 2, PARSE_JSON('{"a": [10, 20, 30], "b.c": 1}'), 0, 'b.c';
INSERT INTO o SELECT 3, PARSE_JSON('[0, 1, 2]'), -1, 'zz';
INSERT INTO o SELECT 4, PARSE_JSON('{"-1": 5}'), 0, '-1';
"""


@pytest.fixture(scope="module")
def session() -> tuple[duckdb.DuckDBPyConnection, dict]:
    con = duckdb.connect()
    snowflake_udf.register(con)
    made = sf.translate(_SETUP)
    con.execute(made.duckdb_sql)
    return con, dict(made.tables)


def _answers(session, code: str) -> list[object]:
    con, tables = session
    translation = sf.translate(code, tables=tables)
    assert translation.runnable, translation.first_refusal()
    return [row[0] for row in con.execute(translation.duckdb_sql).fetchall()]


@pytest.mark.parametrize("expression, want", [
    # WR-1077: a VARIANT column given to an ARRAY function
    ("ARRAY_SORT(w)", [[-1, 2.5, 3]]),
    ("ARRAY_SIZE(w)", [3]),
    ("ARRAY_SLICE(w, 0, 2)", [[3, -1]]),
    ("ARRAY_DISTINCT(w)", [[3, -1, 2.5]]),
    ("ARRAY_CONTAINS(2.5::VARIANT, w)", [True]),
    # WR-1076: ordered by value
    ("ARRAY_SORT(a)", [[-1, 0, 1, 7]]),
    ("ARRAY_MIN(a)", [-1]),
    ("ARRAY_MAX(a)", [7]),
    ("ARRAY_SORT(a, FALSE)", [[7, 1, 0, -1]]),
    ("ARRAY_MAX(w)", [3]),
    ("ARRAY_SORT(s)", [["a", "b", "c"]]),
    ("ARRAY_MIN(s)", ["a"]),
    ("ARRAY_SORT(ARRAY_DISTINCT(ARRAY_CAT(a, a)))", [[-1, 0, 1, 7]]),
    ("ARRAY_SORT(ARRAY_SORT(a))", [[-1, 0, 1, 7]]),
    ("ARRAY_SORT(PARSE_JSON('[10,9]')::ARRAY)", [[9, 10]]),
    # Snowflake's defaults: an SQL NULL last ascending and first descending, and MIN and MAX skip it
    ("ARRAY_SORT(b)", [[-2, 3, None]]),
    ("ARRAY_SORT(b, TRUE, TRUE)", [[None, -2, 3]]),
    ("ARRAY_SORT(b, FALSE)", [[None, 3, -2]]),
    ("ARRAY_MIN(b)", [-2]),
    ("ARRAY_MAX(b)", [3]),
])
def test_variant_arrays_answer_as_snowflake(session, expression: str, want: list[object]) -> None:
    assert _answers(session, f"SELECT {expression} FROM t WHERE k = 1") == want


def test_an_array_that_mixes_types_stops_by_name(session) -> None:
    con, tables = session
    for expression in ("ARRAY_SORT(m)", "ARRAY_MIN(m)", "ARRAY_MAX(m)"):
        translation = sf.translate(f"SELECT {expression} FROM t WHERE k = 1", tables=tables)
        with pytest.raises(duckdb.Error, match="SFN-092"):
            con.execute(translation.duckdb_sql).fetchall()


@pytest.mark.parametrize("expression, want", [
    ("a[n]", [10, 20, None]),  # n = 0, 1, -1
    ("a[n + 1]", [20, 30, 10]),
    ("a[ABS(n)]", [10, 20, 20]),
    ("w[n]", ["10", "20", None]),  # read as GET(v, n) is, as JSON
    ("GET(a, n)", ["10", "20", None]),
    ("u.a[n]", [10, 20, None]),
    ("a[0]", [10, 10, 10]),
])
def test_an_index_reads_from_zero_and_a_negative_one_is_null(session, expression: str, want: list[object]) -> None:
    assert _answers(session, f"SELECT {expression} FROM u ORDER BY k") == want


def test_a_column_of_a_table_the_session_did_not_make_is_left_as_before() -> None:
    sql = sf.translate("SELECT a[n], ARRAY_SORT(a) FROM t").duckdb_sql
    assert sql == "SELECT a[n], LIST_SORT(a) FROM t"


def _nested(form: str, depth: int) -> str:
    inner = "a"
    for _ in range(depth):
        inner = form.format(inner)
    return f"CREATE TABLE t (a ARRAY, n INT); SELECT {inner} FROM t"


_FORMS = ["ARRAY_SORT({})", "ARRAY_MAX(ARRAY_SORT({}))", "ARRAY_SORT(ARRAY_DISTINCT({}))", "a[{}[0]::INT]"]


@pytest.mark.parametrize("form", _FORMS)
def test_the_sql_grows_linearly_with_nesting(form: str) -> None:
    four, eight, sixteen = (len(sf.translate(_nested(form, d)).duckdb_sql) for d in (4, 8, 16))
    assert sixteen - eight <= 2 * (eight - four) + 200


@pytest.mark.parametrize("form", _FORMS[:2])
def test_the_time_to_rewrite_grows_linearly_with_nesting(form: str) -> None:
    # As in test_snowflake_array_nesting: 8 rewrites a sample, 16 levels against 4
    def took(depth: int) -> float:
        code = _nested(form, depth)
        with gc_paused():
            start = time.thread_time()
            for _ in range(8):
                sf.translate(code)
            return time.thread_time() - start
    four, sixteen = min(took(4) for _ in range(2)), min(took(16) for _ in range(2))
    assert sixteen < 8 * four + 0.1


def _nested_index(column: str, depth: int) -> str:
    code = "n"
    for _ in range(depth):
        code = f"{column}[{code}]"
    return f"SELECT {code} FROM u"


@pytest.mark.parametrize("column", ["a", "w"])
def test_nested_index_reads_grow_the_sql_by_the_same_amount_per_level(session, column: str) -> None:
    # WR-1075: the SQL grows by a fixed amount per level. The old doubling wasn't in the SQL text (it grew 47
    # characters per level too) but in DuckDB's expansion of NULLIF into a CASE holding the index twice, and in
    # its binding of -> once per overload; so neither may come back in the index guard. Exact, so no clock.
    _, tables = session
    sqls = [sf.translate(_nested_index(column, depth), tables=tables).duckdb_sql for depth in range(4, 12)]
    steps = {len(b) - len(a) for a, b in zip(sqls, sqls[1:], strict=False)}
    assert len(steps) == 1, [len(sql) for sql in sqls]
    assert "NULLIF" not in sqls[-1].upper() and "->" not in sqls[-1]


@pytest.mark.parametrize("column", ["a", "w"])
def test_nested_index_reads_take_linear_time_to_run(session, column: str) -> None:
    # WR-1075 (Security on #4098): the negative-index guard was NULLIF(GREATEST(i, -1), -1), which DuckDB expands
    # to a CASE holding i twice, so a[a[...a[n]]] did twice the work at each level (88 s at 14 levels): 20 levels
    # would cost about 1,000 times 10. The index is now read once. GET is written json_extract, as DuckDB bound
    # -> again for each overload it tried (w[...] 20 deep took 9 s to bind). The SQL is linear (above), but
    # DuckDB's own binding of nested calls isn't: plain LEAST(GREATEST(...)) nesting costs about 4 times as much
    # at each doubling of the depth, and Windows CI measured 21 times for 20 levels against 5. So 20 levels are
    # held against 10, with room for DuckDB's own growth and a floor for Windows' 15.6 ms clock tick, which
    # still stops any doubling per level. process_time counts DuckDB's worker threads too.
    con, tables = session

    def took(depth: int) -> float:
        translation = sf.translate(_nested_index(column, depth), tables=tables)
        assert translation.runnable, translation.first_refusal()
        start = time.process_time()
        for _ in range(8):
            con.execute(translation.duckdb_sql).fetchall()
        return time.process_time() - start
    ten, twenty = min(took(10) for _ in range(3)), min(took(20) for _ in range(3))
    assert twenty < 8 * ten + 0.5


@pytest.mark.parametrize("expression, want", [
    ("u.a[n - 1]", [None, 10, None]),
    ("GET(u.w, n - 1)", [None, 10, None]),
    ("u.a[u.a[n] - 9]", [20, None, None]),
])
def test_nested_and_negative_index_answers(session, expression: str, want: list[object]) -> None:
    got = _answers(session, f"SELECT {expression} FROM u ORDER BY k")
    assert [None if g is None else int(str(g)) for g in got] == want


# Second's review of #4098: guards that keep wrong answers out, each pinned so that removing it fails a test.


@pytest.mark.parametrize("array", [
    "PARSE_JSON('[1, {\"a\": 1}]')",  # an object (family 0)
    "PARSE_JSON('[2, [1], 1]')",  # a nested array (family 0)
    "PARSE_JSON('[1, true, 0]')",  # a boolean beside numbers (family 2 against 1)
    "PARSE_JSON('[[2], [1]]')",  # only nested arrays: one family, but not one Snowflake orders as here
])
@pytest.mark.parametrize("function", ["ARRAY_SORT", "ARRAY_MIN"])
def test_an_array_of_mixed_families_stops_by_name(session, function: str, array: str) -> None:
    con, tables = session
    translation = sf.translate(f"SELECT {function}({array}::ARRAY)", tables=tables)
    with pytest.raises(duckdb.Error, match="SFN-092"):
        con.execute(translation.duckdb_sql).fetchall()


def test_an_array_of_one_family_sorts(session) -> None:
    assert _answers(session, "SELECT ARRAY_SORT(PARSE_JSON('[true, false]')::ARRAY)") == [[False, True]]


def test_an_array_column_in_a_window_key_has_no_stop(session) -> None:
    # DuckDB 2.0 refuses a volatile ERROR() in a window's ORDER BY, so SFN-087's list text stays out of it
    con, tables = session
    translation = sf.translate("SELECT k, ROW_NUMBER() OVER (ORDER BY a::VARCHAR) FROM u ORDER BY k", tables=tables)
    assert "ERROR(" not in translation.duckdb_sql
    assert [row[1] for row in con.execute(translation.duckdb_sql).fetchall()] == [1, 2, 3]


def test_a_with_query_of_a_table_name_hides_the_table_columns(session) -> None:
    _, tables = session
    shadowed = sf.translate("WITH u AS (SELECT 'xyz' AS a, 1 AS n) SELECT a[n] FROM u", tables=tables)
    plain = sf.translate("SELECT a[n] FROM u", tables=tables)
    assert "list_extract" in plain.duckdb_sql.lower()
    assert "list_extract" not in shadowed.duckdb_sql.lower()


def test_a_source_whose_columns_are_unknown_leaves_unqualified_columns_alone(session) -> None:
    _, tables = session
    joined = sf.translate("SELECT u.k FROM u, elsewhere AS y WHERE a[n] = 10", tables=tables)
    qualified = sf.translate("SELECT u.k FROM u, elsewhere AS y WHERE u.a[u.n] = 10", tables=tables)
    assert "list_extract" not in joined.duckdb_sql.lower()
    assert "list_extract" in qualified.duckdb_sql.lower()


def test_a_split_column_is_named_by_its_call(session) -> None:
    con, _ = session
    translation = sf.translate("SELECT SPLIT(s0::VARCHAR, ',') FROM (SELECT 'a,b' AS s0)")
    assert con.execute(translation.duckdb_sql).description[0][0] == "SPLIT(CAST(s0 AS TEXT), ',')"


def test_an_index_at_the_top_of_bigint_reads_null(session) -> None:
    assert _answers(session, "SELECT a[n + 9223372036854775806] FROM u ORDER BY k") == [None, None, None]


@pytest.mark.parametrize("expression, want", [
    # Second on #4098: the negative-index guard stopped DuckDB's binder on a VARCHAR key column
    ("GET(w, key)", ["[10,20,30]", "1", None, "5"]),  # text '-1' is a key
    ("w[key]", ["[10,20,30]", "1", None, "5"]),
    ("GET(GET(w, key), n)", ["20", None, None, None]),
    ("w[key][n]", ["20", None, None, None]),
    ("GET(w, n)", [None, None, None, None]),  # an object read by number, and a negative index
])
def test_a_text_key_column_reads_an_object(session, expression: str, want: list[object]) -> None:
    got = _answers(session, f"SELECT {expression} FROM o ORDER BY k")
    assert [None if g is None else str(g) for g in got] == want
