"""SFX-091: Snowflake's CREATE TABLE t (a NUMBER(38, 0), b VARCHAR) AS query gives the query's columns the
listed names and types (docs.snowflake.com, sql/create-table, CREATE TABLE ... AS SELECT with column
definitions). DuckDB takes no types in that list, so it stopped with a raw parser error. The query now
casts its columns to the listed types inside the one CREATE statement, so a query that stops leaves an old
table as it was. A constraint in the list, or a query whose width isn't plain, stops by name (SFN-089)."""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    snowflake_udf.register(con)
    return con


def _run(con: duckdb.DuckDBPyConnection, code: str) -> list[tuple[object, ...]] | None:
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    cursor = con.execute(translation.duckdb_sql)
    return cursor.fetchall() if cursor.description else None


@pytest.mark.parametrize("code, want, types", [
    ("CREATE TABLE ct (a NUMBER(38,0), b VARCHAR) AS SELECT 1.6, 'x'", [(2, "x")], ["DECIMAL(38,0)", "VARCHAR"]),
    ("CREATE TABLE ct (a NUMBER(10,2), b) AS SELECT 2.345, 7 UNION ALL SELECT 3, 8",
     [(2.35, 7), (3, 8)], ["DECIMAL(10,2)", "INTEGER"]),
    ("CREATE TABLE ct (a INT, b STRING) AS WITH w AS (SELECT 1 x, 'q' y) SELECT x, y FROM w",
     [(1, "q")], ["BIGINT", "VARCHAR"]),
    ("CREATE TABLE ct (a TIMESTAMP_NTZ, b DATE) AS SELECT '2024-01-01 10:00:00', '2024-02-03'",
     [("2024-01-01 10:00:00", "2024-02-03")], ["TIMESTAMP", "DATE"]),
    ("CREATE TABLE ct (\"Mixed\" INT, b INT) AS SELECT 1, 2", [(1, 2)], ["BIGINT", "BIGINT"]),
])
def test_the_listed_types_are_given(con, code, want, types) -> None:
    _run(con, code)
    rows = con.execute("SELECT * FROM ct ORDER BY 1").fetchall()
    assert [tuple(float(v) if hasattr(v, "as_tuple") else (str(v) if hasattr(v, "isoformat") else v) for v in r)
            for r in rows] == want
    described = con.execute("SELECT data_type FROM information_schema.columns WHERE table_name = 'CT' "
                            "ORDER BY ordinal_position").fetchall()
    assert [d[0] for d in described] == types


def test_the_names_are_snowflakes(con) -> None:
    _run(con, "CREATE TABLE ct (\"Mixed\" INT, plain INT) AS SELECT 1, 2")
    assert [d[0] for d in con.execute("SELECT * FROM ct").description] == ["Mixed", "PLAIN"]


def test_a_query_that_stops_leaves_the_old_table(con) -> None:
    _run(con, "CREATE TABLE ct (a INT) AS SELECT 5")
    with pytest.raises(duckdb.Error):
        _run(con, "CREATE OR REPLACE TABLE ct (a INT, b STRING) AS SELECT 1 / 0, 'x'")
    assert con.execute("SELECT * FROM ct").fetchall() == [(5,)]


def test_a_name_only_list_is_as_before() -> None:
    assert "__sf_q" not in sf.translate("CREATE TABLE ct (a, b) AS SELECT 1, 2").duckdb_sql


@pytest.mark.parametrize("code, why", [
    ("CREATE TABLE ct (a INT NOT NULL, b STRING) AS SELECT 1, 'x'", "constraint or comment"),
    ("CREATE TABLE ct (a INT, b STRING) AS SELECT * FROM t", "aren't plain"),
    ("CREATE TABLE ct (a INT, b STRING) AS SELECT 1, 2, 3", "names 2 columns and the query gives 3"),
])
def test_what_the_rewrite_cant_keep_stops_by_name(code, why) -> None:
    translation = sf.translate(code)
    assert not translation.runnable and "SFN-089" in repr(translation.statements[0].notes)
    assert why in translation.first_refusal()
