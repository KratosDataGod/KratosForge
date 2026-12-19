"""WR-990: Databricks SQL (ANSI on) stops on elt's index past its values (INVALID_ARRAY_INDEX), as Spark does;
here it was NULL. Spark SQL (ANSI off) and try() keep NULL. Answers are PySpark 3.5.5's."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _run(session, code, dialect="databricks"):
    result = session.execute(CellRequest(f"SELECT {code} AS a FROM (SELECT 3 AS n)", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    rows = output.get("rows")
    assert rows is not None and len(rows) == 1, rows
    return rows[0][0]


@pytest.mark.parametrize("code, index", [
    ("elt(3, 'a', 'b')", 3), ("elt(0, 'a', 'b')", 0), ("elt(-1, 'a', 'b')", -1), ("elt(n, 'a', 'b')", 3),
    ("elt(n, 'a', 'b') IS NULL", 3),
])
def test_databricks_elt_index_out_of_range_stops(session, code, index):
    got = _run(session, code)
    assert isinstance(got, str) and f"[INVALID_ARRAY_INDEX] The index {index} is out of bounds. The array has 2 " \
        "elements." in got, got


@pytest.mark.parametrize("code, want", [
    ("elt(2, 'a', 'b')", "b"), ("elt(NULL, 'a', 'b')", None), ("elt(CAST(NULL AS INT), 'a', 'b')", None),
    ("elt(2, 'a', NULL)", None), ("try(elt(3, 'a', 'b'))", None), ("elt(n, 'a', 'b', 'c')", "c"),
])
def test_databricks_elt_in_range_or_null_answers(session, code, want):
    assert _run(session, code) == want


@pytest.mark.parametrize("code", ["elt(3, 'a', 'b')", "elt(0, 'a', 'b')", "elt(n, 'a', 'b')"])
def test_spark_sql_elt_out_of_range_is_null(session, code):
    assert _run(session, code, "spark") is None
