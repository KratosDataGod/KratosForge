"""SFX-094 (WR-1048): PIVOT ... IN (ANY [ORDER BY ...]) (docs.snowflake.com, sql-reference/constructs/pivot) was
refused here (SFN-024), and DEFAULT ON NULL gave a raw DuckDB parser error. ANY runs as DuckDB's own PIVOT
statement in a subquery, with Snowflake's column names; DEFAULT ON NULL (x) gives x for a NULL result. What DuckDB
can't do as Snowflake does stops by name: NULL in the pivot column (Snowflake gives it a column), ORDER BY a
column that isn't text (DuckDB orders by name), another ORDER BY, a view, a subquery in IN."""

from __future__ import annotations

import time

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf
from tests.cpu_time import gc_paused

_QUARTERS = ["'2023_Q1'", "'2023_Q2'", "'2023_Q3'", "'2023_Q4'"]


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    snowflake_udf.register(con)
    # sums that give Snowflake's reference output for quarterly_sales
    con.execute("""CREATE TABLE quarterly_sales AS SELECT * FROM (VALUES
        (1, '2023_Q1', 10000), (1, '2023_Q1', 400), (1, '2023_Q2', 8000), (1, '2023_Q3', 11000), (1, '2023_Q4', 18000),
        (2, '2023_Q1', 39500), (2, '2023_Q2', 90700), (2, '2023_Q3', 12000), (2, '2023_Q4', 5300),
        (3, '2023_Q3', 2700), (3, '2023_Q4', 28900)) AS v(empid, quarter, amount)""")
    con.execute("CREATE TABLE n AS SELECT * FROM (VALUES ('a', 2, 1.5), ('a', 10, 2.0), ('b', 2, 3.0)) AS v(k, yr, x)")
    return con


def _run(con: duckdb.DuckDBPyConnection, code: str) -> tuple[list[str], list[tuple[object, ...]]]:
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    result = con.sql(translation.duckdb_sql)
    return result.columns, result.fetchall()


def test_snowflakes_any_order_by_example(con) -> None:
    columns, rows = _run(con, "SELECT * FROM quarterly_sales PIVOT(SUM(amount) FOR quarter IN (ANY ORDER BY quarter)) "
                              "ORDER BY empid")
    assert columns == ["empid", *_QUARTERS]
    assert rows == [(1, 10400, 8000, 11000, 18000), (2, 39500, 90700, 12000, 5300), (3, None, None, 2700, 28900)]


def test_default_on_null_with_any(con) -> None:
    _, rows = _run(con, "SELECT * FROM quarterly_sales PIVOT(SUM(amount) FOR quarter IN (ANY ORDER BY quarter) "
                        "DEFAULT ON NULL (0)) ORDER BY empid")
    assert rows[2] == (3, 0, 0, 2700, 28900)


def test_default_on_null_with_written_values(con) -> None:
    # DuckDB's PIVOT has no DEFAULT ON NULL: this was a parser error
    columns, rows = _run(con, "SELECT * FROM quarterly_sales PIVOT(SUM(amount) FOR quarter IN ('2023_Q1', '2023_Q3') "
                              "DEFAULT ON NULL (-1)) ORDER BY empid")
    assert columns == ["empid", "'2023_Q1'", "'2023_Q3'"] and rows[2] == (3, -1, 2700)


def test_an_aggregate_alias_follows_the_value(con) -> None:
    columns, _ = _run(con, "SELECT * FROM quarterly_sales PIVOT(SUM(amount) AS total FOR quarter IN (ANY ORDER BY "
                           "quarter))")
    written, _ = _run(con, "SELECT * FROM quarterly_sales PIVOT(SUM(amount) AS total FOR quarter IN ('2023_Q1'))")
    assert columns[1] == written[1] == "'2023_Q1'_total"


def test_qualified_names_an_alias_and_a_subquery_source(con) -> None:
    columns, rows = _run(con, "SELECT p.empid, p.\"'2023_Q4'\" FROM quarterly_sales AS s PIVOT(MAX(s.amount) FOR "
                              "s.quarter IN (ANY)) AS p WHERE p.empid > 1 ORDER BY p.empid")
    assert rows == [(2, 5300), (3, 28900)]
    _, rows = _run(con, "SELECT * FROM (SELECT empid, quarter, amount FROM quarterly_sales WHERE empid = 3) "
                        "PIVOT(COUNT(amount) FOR quarter IN (ANY ORDER BY quarter))")
    assert rows == [(3, 1, 1)]


def test_any_in_a_cte_and_a_create_table(con) -> None:
    translation = sf.translate("CREATE TABLE p AS WITH q AS (SELECT * FROM quarterly_sales) "
                               "SELECT * FROM q PIVOT(SUM(amount) FOR quarter IN (ANY ORDER BY quarter))")
    con.execute(translation.duckdb_sql)
    assert con.execute("SELECT count(*) FROM p").fetchone() == (3,)


def test_any_on_numbers_without_order_by(con) -> None:
    columns, rows = _run(con, "SELECT * FROM n PIVOT(SUM(x) FOR yr IN (ANY)) ORDER BY k")
    assert sorted(columns[1:]) == ["10", "2"]
    assert [dict(zip(columns, r, strict=True))["2"] for r in rows] == [1.5, 3.0]


@pytest.mark.parametrize("code, says", [
    ("SELECT * FROM n PIVOT(SUM(x) FOR yr IN (ANY ORDER BY yr))", "ORDER BY a column that isn't text"),
    (("SELECT * FROM (SELECT empid, NULLIF(quarter, '2023_Q4') AS quarter, amount FROM quarterly_sales) "
     "PIVOT(SUM(amount) FOR quarter IN (ANY))"), "of a column that holds NULL"),
])
def test_what_duckdb_would_answer_otherwise_stops_by_name(con, code, says) -> None:
    translation = sf.translate(code)
    assert translation.runnable
    with pytest.raises(duckdb.Error, match="SFN-024") as stopped:
        con.sql(translation.duckdb_sql).fetchall()
    assert says in str(stopped.value)


@pytest.mark.parametrize("code, title", [
    ("SELECT * FROM n PIVOT(SUM(x) FOR yr IN (ANY ORDER BY yr DESC))", "PIVOT on ANY with this ORDER BY"),
    ("SELECT * FROM n PIVOT(SUM(x) FOR yr IN (ANY ORDER BY k))", "PIVOT on ANY with this ORDER BY"),
    ("CREATE VIEW v AS SELECT * FROM n PIVOT(SUM(x) FOR yr IN (ANY))", "PIVOT on ANY in a view"),
    ("SELECT * FROM n PIVOT(SUM(x) FOR yr IN (SELECT DISTINCT yr FROM n))", "PIVOT on a subquery"),
])
def test_what_runs_only_in_snowflake_is_refused_by_name(code, title) -> None:
    translation = sf.translate(code)
    assert not translation.runnable
    assert translation.statements[0].notes[0].id == "SFN-024" and translation.statements[0].notes[0].title == title


def test_unpivot_is_unchanged(con) -> None:
    _, rows = _run(con, "SELECT * FROM n UNPIVOT(v FOR c IN (x)) ORDER BY k, yr")
    assert len(rows) == 3


def _joined(n: int) -> str:
    pivots = " CROSS JOIN ".join(f"(SELECT * FROM quarterly_sales PIVOT(SUM(amount) FOR quarter IN (ANY ORDER BY "
                                 f"quarter) DEFAULT ON NULL (0))) AS p{i}" for i in range(n))
    return f"SELECT count(*) FROM {pivots}"


def test_the_rewrite_grows_linearly_with_the_number_of_pivots(con) -> None:
    sizes = {n: len(sf.translate(_joined(n)).duckdb_sql) for n in (2, 4, 8, 16)}
    step = sizes[4] - sizes[2]
    assert sizes[8] - sizes[4] <= 2 * step + 64 and sizes[16] - sizes[8] <= 4 * step + 128
    assert _run(con, _joined(2))[1] == [(9,)]
    with gc_paused():
        start = time.thread_time()
        sf.translate(_joined(32))
        assert time.thread_time() - start < 5
