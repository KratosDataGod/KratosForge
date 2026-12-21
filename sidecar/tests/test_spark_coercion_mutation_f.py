"""Mutation tests for spark_coercion.py, batch 870 (docs/quality/mutation/batch-870.md): a set operation whose
SELECTs project a star (WR-1081), a set operation over VALUES, and array()'s text folded first in Databricks SQL
(WR-995). Answers are PySpark 3.5.5's."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE TABLE words AS SELECT '1 day' AS w", "sql", "spark"))
    yield session
    session.close()


def _query(session, sql, dialect):
    result = session.execute(CellRequest(sql, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return [list(row) for row in output["rows"]]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_a_set_operation_over_values_still_answers(session, dialect):
    # VALUES in parentheses is no SELECT: the set operation isn't typed, and the query runs as it was
    assert _query(session, "SELECT 'a' AS x UNION ALL (VALUES ('b'))", dialect) == [["a"], ["b"]]


def test_spark_sql_text_beside_values_number_is_text(session):
    assert _query(session, "SELECT 'a' AS x UNION ALL (VALUES (1))", "spark") == [["a"], ["1"]]


SQL_COLUMN_FIRST = "SELECT n, INTERVAL '1' DAY AS x FROM (SELECT 1 AS n) UNION ALL SELECT 2, 'a'"


def test_a_column_is_no_star_spark(session):
    # n is a column, not t.*: the interval's column is still typed
    assert _query(session, SQL_COLUMN_FIRST, "spark") == [[1, "INTERVAL '1' DAY"], [2, "a"]]


def test_a_column_is_no_star_databricks(session):
    got = _query(session, SQL_COLUMN_FIRST, "databricks")
    assert isinstance(got, str) and "[INCOMPATIBLE_COLUMN_TYPE]" in got, got


@pytest.mark.parametrize("sql, rows", [
    ("SELECT w AS x FROM words UNION ALL SELECT * FROM (SELECT 'b' AS x)", [["1 day"], ["b"]]),
    ("SELECT w, INTERVAL '1' DAY AS x FROM words UNION ALL SELECT * FROM (SELECT 'b' AS w, 'c' AS x)",
     [["1 day", "INTERVAL '1' DAY"], ["b", "c"]]),
])
def test_a_written_column_beside_a_star(session, sql, rows):
    # a written value whose type isn't known as written (a column) is no interval
    assert _query(session, sql, "spark") == rows


def test_a_star_beside_an_interval_with_a_table_the_cell_creates(session):
    # the cell's own table isn't in the schema yet, so its column can't be resolved; the star's text still is
    sql = ("CREATE TABLE made_here AS SELECT 1 AS k; SELECT INTERVAL '1' DAY AS x FROM made_here WHERE k = 1 "
           "UNION ALL SELECT * FROM (SELECT 'a' AS x)")
    assert _query(session, sql, "spark") == [["INTERVAL '1' DAY"], ["a"]]


def test_a_star_that_cant_be_expanded_leaves_the_other_set_operation_typed(session):
    # the second UNION's star reads a table the cell creates (not expanded); the first UNION is typed all the same
    sql = ("CREATE TABLE made_here2 AS SELECT 'a' AS c1, '3 days' AS c2; "
           "SELECT a.x FROM (SELECT INTERVAL '1' DAY AS x UNION ALL SELECT * FROM (SELECT 'a' AS x)) a "
           "CROSS JOIN (SELECT 'p' AS p, INTERVAL '2' DAY AS y UNION ALL SELECT * FROM made_here2) b ORDER BY a.x")
    assert _query(session, sql, "spark") == [["INTERVAL '1' DAY"], ["INTERVAL '1' DAY"], ["a"], ["a"]]


@pytest.mark.parametrize("code, want", [
    ("array(1, 2.5, '3')", "array<decimal(21,1)>"), ("array('3', 1, 2.5)", "array<decimal(21,1)>"),
    ("array(2.5, 1, '3')", "array<double>"),
])
def test_databricks_array_text_is_folded_first(session, code, want):
    # findWiderCommonType folds the text first, then the others in order: '3' with 1 is a bigint, and a bigint
    # with 2.5 a decimal(21,1); '3' with 2.5 is a double. Left to right, 1 with 2.5 is a decimal and that with
    # text a double
    assert _query(session, f"SELECT typeof({code})", "databricks") == [[want]]
