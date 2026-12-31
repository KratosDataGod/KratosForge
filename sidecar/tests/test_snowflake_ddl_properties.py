"""SFX-092: dbt and hand-written Snowflake DDL carry properties that change nothing a query on this PC answers:
CREATE SECURE VIEW, COPY GRANTS, DATA_RETENTION_TIME_IN_DAYS, CHANGE_TRACKING. sqlglot can't write them for
DuckDB, so the whole cell was refused. They are left out now. COMMENT on a table, view or table column becomes
DuckDB's COMMENT ON, so the comment is kept. ALTER TABLE ... SET of a Snowflake-only property stops by name
(SFN-090) where it gave a raw parser error."""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    snowflake_udf.register(con)
    _run(con, "CREATE TABLE base (a INT); INSERT INTO base VALUES (1), (2)")
    return con


def _run(con: duckdb.DuckDBPyConnection, code: str) -> list[tuple[object, ...]] | None:
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    cursor = con.execute(translation.duckdb_sql)
    return cursor.fetchall() if cursor.description else None


@pytest.mark.parametrize("code", [
    "CREATE SECURE VIEW v AS SELECT a FROM base",
    "CREATE OR REPLACE SECURE VIEW v COPY GRANTS AS SELECT a FROM base",
    "CREATE OR REPLACE TRANSIENT TABLE v COPY GRANTS AS SELECT a FROM base",
    "CREATE OR REPLACE TABLE v DATA_RETENTION_TIME_IN_DAYS = 1 CHANGE_TRACKING = TRUE AS SELECT a FROM base",
    "CREATE TABLE v (a INT) MAX_DATA_EXTENSION_TIME_IN_DAYS = 14; INSERT INTO v SELECT a FROM base",
])
def test_properties_that_change_nothing_here_are_left_out(con, code) -> None:
    _run(con, code)
    assert con.execute("SELECT * FROM v ORDER BY 1").fetchall() == [(1,), (2,)]


def test_comments_are_kept(con) -> None:
    _run(con, "CREATE TABLE t (a INT COMMENT 'id', b STRING NOT NULL COMMENT 'it''s') COMMENT = 'tbl'")
    _run(con, "CREATE VIEW v (x COMMENT 'not kept') COMMENT = 'view' AS SELECT a FROM base")
    _run(con, "CREATE TABLE c (n NUMBER(10, 0) COMMENT 'amount', s) COMMENT = 'ctas' AS SELECT 1.4, 'q'")
    tables = con.execute("SELECT table_name, comment FROM duckdb_tables() UNION ALL "
                         "SELECT view_name, comment FROM duckdb_views() WHERE NOT internal ORDER BY 1").fetchall()
    assert tables == [("BASE", None), ("C", "ctas"), ("T", "tbl"), ("V", "view")]
    columns = con.execute("SELECT table_name, column_name, comment FROM duckdb_columns() "
                          "WHERE comment IS NOT NULL ORDER BY 1, 2").fetchall()
    assert columns == [("C", "N", "amount"), ("T", "A", "id"), ("T", "B", "it's")]
    assert con.execute("SELECT * FROM c").fetchall() == [(1, "q")]
    assert con.execute("SELECT x FROM v ORDER BY 1").fetchall() == [(1,), (2,)]


def test_alter_table_set_comment(con) -> None:
    _run(con, "ALTER TABLE base SET COMMENT = 'first'")
    _run(con, "ALTER TABLE base SET CHANGE_TRACKING = TRUE COMMENT = 'second'")
    assert con.execute("SELECT comment FROM duckdb_tables()").fetchall() == [("second",)]


@pytest.mark.parametrize("code", ["ALTER TABLE base SET DATA_RETENTION_TIME_IN_DAYS = 0",
                                  "ALTER TABLE base SET CHANGE_TRACKING = TRUE"])
def test_alter_table_set_of_a_snowflake_property_stops_by_name(code) -> None:
    translation = sf.translate(code)
    assert not translation.runnable and "SFN-090" in repr(translation.statements[0].notes)
