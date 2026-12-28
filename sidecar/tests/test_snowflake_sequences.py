"""SFX-093: Snowflake sequences (docs.snowflake.com, sql/create-sequence and user-guide/querying-sequences) were
refused here (SFN-011), and seq.NEXTVAL gave a raw binder error. CREATE SEQUENCE is DuckDB's, with Snowflake's
defaults (START 1, INCREMENT 1), and seq.NEXTVAL is nextval(), also in a column's DEFAULT. Snowflake promises
unique values in the increment's direction, not consecutive ones, and DuckDB's consecutive values keep that."""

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


def test_nextval_counts_from_the_defaults(con) -> None:
    _run(con, "CREATE SEQUENCE s")
    assert _run(con, "SELECT s.NEXTVAL") == [(1,)]
    assert _run(con, "SELECT s.nextval AS a, s.NEXTVAL AS b") == [(2, 3)]  # each reference its own value


@pytest.mark.parametrize("create, want", [
    ("CREATE OR REPLACE SEQUENCE s START = 10 INCREMENT = 5", [(10,), (15,), (20,)]),
    ("CREATE SEQUENCE s START WITH -5 INCREMENT BY -1 ORDER", [(-5,), (-6,), (-7,)]),
    ("CREATE SEQUENCE IF NOT EXISTS s WITH START 100 NOORDER COMMENT = 'ids'", [(100,), (101,), (102,)]),
])
def test_start_and_increment(con, create, want) -> None:
    _run(con, create)
    assert _run(con, "SELECT s.NEXTVAL FROM TABLE(GENERATOR(ROWCOUNT => 3)) ORDER BY 1 "
                     + ("DESC" if "-1" in create else "")) == want


def test_a_column_default_takes_the_next_value(con) -> None:
    _run(con, "CREATE SEQUENCE ids; CREATE TABLE t (id INT DEFAULT ids.NEXTVAL, a INT)")
    _run(con, "INSERT INTO t (a) VALUES (7), (8); INSERT INTO t SELECT ids.NEXTVAL, 9")
    assert con.execute("SELECT * FROM t ORDER BY id").fetchall() == [(1, 7), (2, 8), (3, 9)]


def test_a_qualified_sequence(con) -> None:
    _run(con, "CREATE SCHEMA stg; CREATE SEQUENCE stg.s START = 3")
    assert _run(con, "SELECT stg.s.NEXTVAL") == [(3,)]


def test_a_comment_is_kept(con) -> None:
    _run(con, "CREATE SEQUENCE s COMMENT = 'order ids'")
    assert con.execute("SELECT comment FROM duckdb_sequences()").fetchall() == [("order ids",)]


def test_a_nextval_column_of_a_table_stays_a_column(con) -> None:
    _run(con, "CREATE TABLE q (nextval INT); INSERT INTO q VALUES (42)")
    assert _run(con, "SELECT q.nextval FROM q") == [(42,)]
    assert _run(con, "SELECT x.NEXTVAL FROM q AS x") == [(42,)]


@pytest.mark.parametrize("code", ["CREATE SEQUENCE s INCREMENT = 0", "CREATE SEQUENCE s START = 99999999999999999999"])
def test_what_isnt_rewritten_is_refused_by_name(code) -> None:
    assert not sf.translate(code).runnable


@pytest.mark.parametrize("code", ["CREATE SEQUENCE s CYCLE", "CREATE SEQUENCE s NOCYCLE",
                                  "CREATE SEQUENCE s START = 1 INCREMENT = 2 CYCLE"])
def test_an_option_other_than_order_is_refused_by_name(code) -> None:
    # Snowflake's CYCLE/NOCYCLE aren't written for DuckDB, so the sequence isn't made with a different rule
    translation = sf.translate(code)
    assert not translation.runnable
    assert "Only START, INCREMENT, ORDER, NOORDER and COMMENT are rewritten" in translation.first_refusal()
