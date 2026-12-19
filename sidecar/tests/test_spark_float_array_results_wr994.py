"""WR-994: a FLOAT element of an array that a function returns (reverse(a)[0], filter, transform, concat,
array_sort, element_at) is widened as a FLOAT is (WR-982, WR-983); sqlglot leaves it untyped, so it stayed a FLOAT:
reverse(array(CAST(0.1 AS FLOAT)))[0] = 0.1 was true. Databricks SQL's map() widens a FLOAT key or value beside
a whole number to DOUBLE, as array() does. Answers are PySpark 3.5.5's (ANSI off for Spark SQL, on for
Databricks SQL)."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _run(session, code, dialect):
    result = session.execute(CellRequest(f"SELECT {code} AS a", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output
    return output["rows"][0][0]


_F = "array(CAST(0.1 AS FLOAT))"


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code, want", [
    (f"reverse({_F})[0] = 0.1", False),
    (f"{_F}[0] = 0.1", False),
    (f"CAST(reverse({_F})[0] / 2 AS STRING)", "0.05000000074505806"),
])
def test_float_element_of_function_result_widens(session, code, want, dialect):
    assert _run(session, code, dialect) == want


@pytest.mark.parametrize("code", [
    f"reverse({_F})[0] * 3", f"filter({_F}, x -> true)[0] * 3", f"transform({_F}, x -> x)[0] * 3",
    f"concat({_F}, array(CAST(0.2 AS FLOAT)))[0] * 3", f"array_sort({_F})[0] * 3",
    f"element_at(reverse({_F}), 1) * 3", f"{_F}[0] * 3",
])
def test_databricks_float_element_times_int_is_double(session, code):
    assert _run(session, f"CAST({code} AS STRING)", "databricks") == "0.30000000447034836"


@pytest.mark.parametrize("code, databricks, spark", [
    ("map('a', CAST(0.1 AS FLOAT), 'b', 1)", "{a -> 0.10000000149011612, b -> 1.0}", "{a -> 0.1, b -> 1.0}"),
    ("map(CAST(0.1 AS FLOAT), 'a', 1, 'b')", "{0.10000000149011612 -> a, 1.0 -> b}", "{0.1 -> a, 1.0 -> b}"),
    ("map('a', CAST(0.1 AS FLOAT), 'b', CAST(0.2 AS FLOAT))", "{a -> 0.1, b -> 0.2}", "{a -> 0.1, b -> 0.2}"),
])
def test_map_float_beside_whole_number(session, code, databricks, spark):
    assert _run(session, f"CAST({code} AS STRING)", "databricks") == databricks
    assert _run(session, f"CAST({code} AS STRING)", "spark") == spark
