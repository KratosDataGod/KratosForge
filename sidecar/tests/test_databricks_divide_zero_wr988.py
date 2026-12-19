"""WR-988, WR-989: Databricks SQL (ANSI on) stops on a zero divisor (DIVIDE_BY_ZERO). A division inside another
((i / z) / 1.0, (i % z) / 1.0) went unguarded: the outer guard held a copy of the division, and the inner
division's guard went to the original, so 7 / 0 was Infinity or NULL. pmod(7, 0) was NULL: its template's %
wasn't the query's own. Answers are PySpark 3.5.5's with spark.sql.ansi.enabled true."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _run(session, code, dialect="databricks", z=0):
    result = session.execute(CellRequest(f"SELECT {code} AS a FROM (SELECT 7 AS i, {z} AS z)", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    rows = output.get("rows")
    assert rows is not None and len(rows) == 1, rows
    return rows[0][0]


@pytest.mark.parametrize("code", [
    "(i / z) / 1.0", "(i % z) / 1.0", "(i / z) / 2", "(i / z) / 2.0D", "(i div z) / 1.0", "(1.5 / z) / 1.0",
    "1.0 / (i / z)", "((i / z) / 2) / 3", "(i % z) % 2", "pmod(7, z)", "pmod(7.5, z)", "pmod(pmod(7, z), 2)",
    "pmod(i / z, 2)",
])
def test_zero_divisor_inside_a_division_stops(session, code):
    got = _run(session, code)
    assert isinstance(got, str) and "DIVIDE_BY_ZERO" in got, got


@pytest.mark.parametrize("code, want", [
    ("(i / z) / 1.0", 3.5), ("(i % z) % 2", 1), ("pmod(-7, z)", 1), ("pmod(7, -z)", 1), ("pmod(-7.5, z)", 0.5),
    ("CAST((CAST(7.5 AS DECIMAL(5,2)) / z) / 3 AS STRING)", "1.250000000000000"),  # Spark 3.5.5 text
    ("typeof((i / z) / 1.0)", "double"),
])
def test_nonzero_divisor_answers_as_before(session, code, want):
    got = _run(session, code, z=2)
    assert got == want or (isinstance(want, float) and float(got) == want), got


@pytest.mark.parametrize("code", ["(NULL / z) / 1.0", "pmod(NULL, z)", "try_divide(7, z) / 1.0"])
def test_null_dividend_is_null_before_the_divisor(session, code):
    assert _run(session, code) is None


@pytest.mark.parametrize("code", ["(i / z) / 1.0", "pmod(7, z)", "(i % z) / 1.0"])
def test_spark_sql_ansi_off_gives_null(session, code):
    assert _run(session, code, "spark") is None
