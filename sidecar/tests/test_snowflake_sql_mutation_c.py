"""Mutation batch 854 (docs/quality/mutation/batch-854.md): snowflake_sql.py's code from #4047 (SFX-090, INSERT
OVERWRITE with a column list) that the targeted re-score showed no test in its set checked. Each expected value is
what Snowflake gives, or the refusal this PC gives where it can't."""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf

SETUP = ("CREATE TABLE t (a INT NOT NULL, b STRING DEFAULT 'd', c INT);"
         "INSERT INTO t VALUES (1, 'x', 5), (2, 'y', 6);")


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    snowflake_udf.register(con)
    con.execute(sf.translate(SETUP).duckdb_sql)
    yield con
    con.close()


def _rows(con: duckdb.DuckDBPyConnection, code: str) -> list[tuple[object, ...]]:
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    con.execute(translation.duckdb_sql)
    return con.execute("SELECT * FROM t ORDER BY a").fetchall()


@pytest.mark.parametrize("code, want", [
    # one row of VALUES: its width is the first (and only) row's
    ("INSERT OVERWRITE INTO t (a, c) VALUES (7, 8)", [(7, "d", 8)]),
    ("INSERT OVERWRITE INTO t (c, b, a) VALUES (0, 'z', 9)", [(9, "z", 0)]),
    # COUNT(*) is one column, not a star
    ("INSERT OVERWRITE INTO t (a) SELECT COUNT(*) FROM t", [(2, "d", None)]),
    ("INSERT OVERWRITE INTO t (a, c) SELECT COUNT(*), MAX(c) FROM t", [(2, "d", 6)]),
])
def test_a_column_list_with_a_query_of_its_width_runs(con, code, want) -> None:
    assert _rows(con, code) == want


@pytest.mark.parametrize("code", [
    "INSERT OVERWRITE INTO t (a) SELECT * FROM t",
    "INSERT OVERWRITE INTO t (a) SELECT t.* FROM t",
    "INSERT OVERWRITE INTO t (a) SELECT * FROM (SELECT 4)",
])
def test_a_star_is_never_counted_as_one_column(code) -> None:
    """t has three columns: a star counted as one would match the list of one, and DuckDB would name only the
    first of the three and insert it, where Snowflake stops on a list and a query of different widths."""
    translation = sf.translate(code)
    assert not translation.runnable
    assert [n.id for n in translation.statements[0].notes] == ["SFN-020"]
    assert "aren't plain" in translation.first_refusal()


@pytest.mark.parametrize("code, want", [
    # functions/listagg: "If the input is empty, an empty string is returned", as when every value is NULL
    ("SELECT LISTAGG(x, ',') FROM (SELECT 'a' AS x WHERE FALSE)", [("",)]),
    ("SELECT LISTAGG(x, ',') FROM (SELECT NULL::VARCHAR AS x)", [("",)]),
])
def test_a_rewrite_that_wraps_its_own_node_still_reaches_the_query(code, want) -> None:
    """SFX-083 puts a node inside its own replacement (COALESCE(LISTAGG(...), '')): the template's argument is a copy
    by default (#4047 added copy=False for templates that name each argument once), so the wrapper isn't lost."""
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    assert duckdb.connect().execute(translation.duckdb_sql).fetchall() == want
