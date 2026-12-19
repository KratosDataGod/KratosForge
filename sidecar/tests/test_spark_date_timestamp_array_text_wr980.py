"""WR-980: Spark gives array(DATE, TIMESTAMP) the type array<timestamp> and writes its text with no zone,
[2024-01-01 00:00:00, 2024-01-01 01:00:00]. The text cast here typed an array by its first element (DATE), so each
element was cast plainly and DuckDB wrote its TIMESTAMPTZ with +00. An array is now typed from all of its elements,
dates and timestamps widened as Spark widens them, nested arrays too. Answers are PySpark 3.5.5's, with
spark.sql.ansi.enabled false for Spark SQL and true for Databricks SQL.

Also the #4007 review carry: where the nesting limit sits for a widened array_except inside nested lambdas."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

DIALECTS = ("spark", "databricks")
D, T, N = "DATE'2024-01-01'", "TIMESTAMP'2024-01-01 01:00:00'", "TIMESTAMP_NTZ'2024-01-01 01:00:00'"


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _run(session, code, dialect):
    result = session.execute(CellRequest(f"SELECT {code} AS a", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    rows = output.get("rows")
    assert rows is not None and len(rows) == 1, rows
    return rows[0][0]


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("code, want", [
    (f"array({D}, {T})", "[2024-01-01 00:00:00, 2024-01-01 01:00:00]"),  # main: ... 00:00:00+00, ... 01:00:00+00
    (f"array({T}, {D})", "[2024-01-01 01:00:00, 2024-01-01 00:00:00]"),
    (f"map(1, {D}, 2, {T})", "{1 -> 2024-01-01 00:00:00, 2 -> 2024-01-01 01:00:00}"),
    (f"array(array({D}), array({T}))", "[[2024-01-01 00:00:00], [2024-01-01 01:00:00]]"),
    (f"array(array({D}), array({N}))", "[[2024-01-01 00:00:00], [2024-01-01 01:00:00]]"),
    (f"array({D}, {N})", "[2024-01-01 00:00:00, 2024-01-01 01:00:00]"),
    (f"array_append(array({D}), {T})", "[2024-01-01 00:00:00, 2024-01-01 01:00:00]"),
    (f"transform(array({D}), x -> array(x, {T}))", "[[2024-01-01 00:00:00, 2024-01-01 01:00:00]]"),
    (f"struct({D}, {T})", "{2024-01-01, 2024-01-01 01:00:00}"),  # a struct keeps each field's own type
    ("array(1, 2.5D)", "[1.0, 2.5]"),
    ("array(1, 2L, NULL)", "[1, 2, null]"),
    ("array(array(1), array(2.5D))", "[[1.0], [2.5]]"),
    ("array(array('a'), array('b'))", "[[a], [b]]"),
    ("transform(array(1), x -> array(x, 2.5D))", "[[1.0, 2.5]]"),
])
def test_date_and_timestamp_elements_written_as_spark(session, dialect, code, want):
    assert _run(session, f"CAST({code} AS STRING)", dialect) == want


def _nested(levels):
    body = "array_except(array(x), array(2.0D))"
    for _ in range(levels - 1):
        body = f"transform(array(1,2), x -> {body})"
    return f"CAST(transform(array(1,2), x -> {body}) AS STRING)"


def test_widened_array_except_answers_four_lambdas_deep(session):
    # the depth limit for a widened array_except in nested lambdas (#4007 review): four levels answer as Spark
    want = "[[1.0], []]"
    for _ in range(3):
        want = f"[{want}, {want}]"
    assert _run(session, _nested(4), "spark") == want


def test_widened_array_except_five_lambdas_deep_is_refused_by_name(session):
    got = _run(session, _nested(5), "spark")
    assert str(got).startswith("error") and "nested too deeply" in str(got), got
