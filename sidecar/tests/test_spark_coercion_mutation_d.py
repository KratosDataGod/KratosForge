"""Kill tests for spark_coercion.py's UNION and comparison typing from WR-986, and for _has_interval, which WR-986
calls again (docs/quality/mutation/batch-858.md). Answers are PySpark 3.5.5's, with spark.sql.ansi.enabled false
for Spark SQL and true for Databricks SQL."""

from __future__ import annotations

import pytest
import sqlglot

from fabric_desktop import spark_coercion
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _query(session, sql, dialect="spark"):
    result = session.execute(CellRequest(sql, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    rows = output.get("rows")
    assert rows is not None, output
    return [list(row) for row in rows]


_DAY = ("interval", "dt", "DAY", "DAY")


@pytest.mark.parametrize("t, want", [
    (_DAY, True),
    (("string",), False),
    (("array", _DAY), True),
    (("array", ("string",)), False),
    (("array", ("array", _DAY)), True),
    (("map", _DAY, ("string",)), True),  # the key alone
    (("map", ("string",), _DAY), True),  # the value alone
    (("map", ("string",), ("int", 3)), False),
    (("map", ("string",), ("array", _DAY)), True),
])
def test_has_interval_looks_inside_arrays_and_maps(t, want):
    assert spark_coercion._has_interval(t) is want


@pytest.mark.parametrize("sql", [
    # a star's width isn't known as written: here the interval is the third column of the first SELECT, and the
    # second SELECT's star is its second and third
    ("SELECT t.*, INTERVAL '1' DAY AS i FROM (SELECT 'a' AS p, 'b' AS q) t "
     "UNION ALL SELECT 'c', u.* FROM (SELECT 'd' AS p, INTERVAL '2' DAY AS q) u"),
    ("SELECT *, INTERVAL '1' DAY AS i FROM (SELECT 'a' AS p, 'b' AS q) "
     "UNION ALL SELECT 'c', u.* FROM (SELECT 'd' AS p, INTERVAL '2' DAY AS q) u"),
])
def test_set_groups_leave_a_select_with_a_star_alone(sql):
    node = sqlglot.parse_one(sql, read="spark")
    assert isinstance(node, sqlglot.exp.SetOperation)
    assert spark_coercion._set_groups(node) == []


def test_set_groups_pair_written_columns():
    node = sqlglot.parse_one("SELECT INTERVAL '1' DAY AS x, 1 AS y UNION ALL SELECT 'a', 2", read="spark")
    groups = spark_coercion._set_groups(node)
    assert len(groups) == 1 and [v.sql("spark") for v in groups[0][0]] == ["INTERVAL '1' DAY", "'a'"]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("query", [
    "SELECT INTERVAL '1' DAY AS x UNION ALL SELECT * FROM (SELECT INTERVAL '2' DAY)",
    "SELECT * FROM (SELECT INTERVAL '2' DAY AS x) UNION ALL SELECT INTERVAL '1' DAY",
])
def test_union_beside_a_select_star_still_answers(session, query, dialect):
    # a SELECT with a star isn't typed here, and the set operation runs as DuckDB runs it: two intervals
    assert _query(session, f"SELECT count(*), count_if(x = INTERVAL '2' DAY) FROM ({query})", dialect) == [[2, 1]]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code", ["INTERVAL '1' DAY = s", "s <> INTERVAL '1' DAY"])
def test_interval_compared_with_a_text_column_stops(session, code, dialect):
    got = _query(session, f"SELECT {code} FROM (SELECT '1 day' AS s)", dialect)
    assert isinstance(got, str) and "BINARY_OP_DIFF_TYPES" in got, got


_TEXT_COLUMN = "SELECT x FROM (SELECT INTERVAL '1' DAY AS x UNION ALL SELECT s FROM (SELECT 'a' AS s)) ORDER BY x"


def test_union_of_interval_and_a_text_column_is_text_in_spark_sql(session):
    assert _query(session, _TEXT_COLUMN) == [["INTERVAL '1' DAY"], ["a"]]


def test_databricks_stops_on_union_of_interval_and_a_text_column(session):
    got = _query(session, _TEXT_COLUMN, "databricks")
    assert isinstance(got, str) and "INCOMPATIBLE_COLUMN_TYPE" in got, got


_ARRAYS = "SELECT x[0] FROM (SELECT array(INTERVAL '1' DAY) AS x UNION ALL SELECT array('a')) ORDER BY 1"


def test_union_of_interval_and_text_arrays_is_text_arrays_in_spark_sql(session):
    assert _query(session, _ARRAYS) == [["INTERVAL '1' DAY"], ["a"]]


def test_databricks_stops_on_union_of_interval_and_text_arrays(session):
    got = _query(session, _ARRAYS, "databricks")
    assert isinstance(got, str) and "INCOMPATIBLE_COLUMN_TYPE" in got, got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_union_of_map_columns_still_answers(session, dialect):
    sql = "SELECT count(*) FROM (SELECT CAST(NULL AS MAP<STRING, INT>) AS m UNION ALL SELECT map('a', 1))"
    assert _query(session, sql, dialect) == [[2]]
