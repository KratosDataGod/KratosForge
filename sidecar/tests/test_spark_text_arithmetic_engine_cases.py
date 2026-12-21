"""Spark SQL (ANSI off) reads text in +, -, *, / and % as a double (ImplicitTypeCasts), so a
STRING column's '2' + 1 is 3.0 and 'x' + 1 NULL; DuckDB stopped with a binder error. Answers are PySpark 3.5.5's. Cases from Dbx parity's WR-1086, folded into WR-1069; the 12-deep chain once came out an INT."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _query(session, sql):
    result = session.execute(CellRequest(sql, "sql", "spark"))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output
    return [[None if v is None else str(v) for v in row] for row in output["rows"]]


@pytest.mark.parametrize(
    "sql, want",
    [
        ("SELECT array(n, s)[1] + 1 FROM (SELECT 1 AS n, '2' AS s)", "3.0"),
        ("SELECT s + 1 FROM (SELECT '2' AS s)", "3.0"),
        ("SELECT s * 2.5 FROM (SELECT '2' AS s)", "5.0"),
        ("SELECT s / 0 FROM (SELECT '2' AS s)", None),
        ("SELECT s % 3 FROM (SELECT '7' AS s)", "1.0"),
        ("SELECT s - s FROM (SELECT ' 1.5 ' AS s)", "0.0"),
        ("SELECT s + 1 FROM (SELECT 'x' AS s)", None),
        ("SELECT typeof(s + 1) FROM (SELECT '2' AS s)", "double"),
        ("SELECT '2' + 1", "3.0"),
        ("SELECT '2' * '3'", "6.0"),
        ("SELECT concat(s, '') + 1 FROM (SELECT '2' AS s)", "3.0"),
        ("SELECT s + d FROM (SELECT '2' AS s, 0.5D AS d)", "2.5"),
        ("SELECT i + '0.5' FROM (SELECT 7 AS i)", "7.5"),
    ],
)
def test_text_in_arithmetic_is_a_double(session, sql, want):
    assert _query(session, sql) == [[want]]


def test_text_arithmetic_grows_linearly_with_nesting(session):
    sql = "SELECT " + "(" * 12 + "s" + " + 1)" * 12 + " FROM (SELECT '2' AS s)"
    assert _query(session, sql) == [["14.0"]]
