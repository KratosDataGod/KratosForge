"""SFX-090: Snowflake's INSERT OVERWRITE INTO t query empties t and inserts the query's rows in one statement
(docs.snowflake.com, sql/insert: OVERWRITE "truncates the target table before inserting"). It was refused here
(SFN-020), though it is common in ELT code. It runs as one DuckDB MERGE that removes every row and inserts the
new ones, so it is all or nothing: a query that stops, a value that won't convert or a NOT NULL column left
NULL leaves the table as it was, as a failed Snowflake statement does. DuckDB's count includes the removed
rows (SFD-015)."""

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
    return con


def _run(con: duckdb.DuckDBPyConnection, code: str) -> None:
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    con.execute(translation.duckdb_sql)


def _rows(con: duckdb.DuckDBPyConnection) -> list[tuple[object, ...]]:
    return con.execute("SELECT * FROM t ORDER BY a").fetchall()


@pytest.mark.parametrize("code, want", [
    ("INSERT OVERWRITE INTO t SELECT a * 10, b, c FROM t", [(10, "x", 5), (20, "y", 6)]),  # reads t as it was
    ("INSERT OVERWRITE INTO t (a, c) SELECT a + 1, 7 FROM t", [(2, "d", 7), (3, "d", 7)]),  # b takes its DEFAULT
    ("INSERT OVERWRITE INTO t (a, c) VALUES (1, 2), (3, 4)", [(1, "d", 2), (3, "d", 4)]),
    ("INSERT OVERWRITE INTO t VALUES (9, 'z', 0)", [(9, "z", 0)]),
    ("INSERT OVERWRITE INTO t (c, a) SELECT 5, 6 UNION ALL SELECT 7, 8", [(6, "d", 5), (8, "d", 7)]),
    ("INSERT OVERWRITE INTO t SELECT * FROM t WHERE a > 100", []),  # no rows: the table is emptied
    ("INSERT OVERWRITE INTO t SELECT * FROM t", [(1, "x", 5), (2, "y", 6)]),
])
def test_insert_overwrite_replaces_the_rows(con, code, want) -> None:
    _run(con, code)
    assert _rows(con) == want


@pytest.mark.parametrize("code", [
    "INSERT OVERWRITE INTO t (a) SELECT NULL",           # NOT NULL
    "INSERT OVERWRITE INTO t (a) SELECT 1 / 0",          # Snowflake stops on a division by zero too
    "INSERT OVERWRITE INTO t SELECT 'q', 'r', 1",        # won't convert
    "INSERT OVERWRITE INTO t SELECT 1, 'r', 1 UNION ALL SELECT NULL, 's', 2",  # the second row fails
])
def test_a_failed_insert_overwrite_leaves_the_table_as_it_was(con, code) -> None:
    with pytest.raises(duckdb.Error):
        _run(con, code)
    assert _rows(con) == [(1, "x", 5), (2, "y", 6)]


def test_it_runs_with_the_count_difference_named() -> None:
    statement = sf.translate("INSERT OVERWRITE INTO t SELECT 1, 'a', 2").statements[0]
    assert statement.verdict == "difference" and [n.id for n in statement.notes] == ["SFD-015"]
    assert statement.duckdb_sql is not None and statement.duckdb_sql.startswith("MERGE INTO ")


@pytest.mark.parametrize("code, why", [
    ("INSERT OVERWRITE INTO t (a, c) SELECT * FROM t", "aren't plain"),
    ("INSERT OVERWRITE INTO t (a, c) SELECT 1, 2, 3", "names 2 columns and the query gives 3"),
])
def test_a_column_list_needs_a_query_of_its_width(code, why) -> None:
    translation = sf.translate(code)
    assert not translation.runnable and "SFN-020" in repr(translation.statements[0].notes)
    assert why in translation.first_refusal()


def test_insert_overwrite_all_stays_refused() -> None:
    translation = sf.translate("INSERT OVERWRITE ALL INTO t VALUES (a, b, c) SELECT 1 a, 'x' b, 2 c")
    assert not translation.runnable


@pytest.mark.parametrize("query, want", [
    ("SELECT * FROM t ORDER BY 1", [(1, "x", 5), (2, "y", 6)]),
    ("SELECT * FROM t ORDER BY 3 DESC", [(2, "y", 6), (1, "x", 5)]),
    ("SELECT c, * FROM t ORDER BY 2 DESC", [(6, 2, "y", 6), (5, 1, "x", 5)]),
])
def test_order_by_a_position_after_a_star_translates(con, query, want) -> None:
    """WR-1043: sqlglot's type pass asserted on ORDER BY 1 after SELECT *, so translate() raised AssertionError."""
    translation = sf.translate(query)
    assert translation.runnable
    assert con.execute(translation.duckdb_sql).fetchall() == want
