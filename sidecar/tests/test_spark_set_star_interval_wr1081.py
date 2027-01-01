"""WR-1081: an interval written in a UNION, INTERSECT or EXCEPT beside text that a star gives (SELECT * FROM a
subquery or table, or t.*) wasn't typed, so Databricks SQL answered where Spark stops ([INCOMPATIBLE_COLUMN_TYPE])
and Spark SQL wrote DuckDB's '1 day' where Spark writes INTERVAL '1' DAY. A star inside a value, count(*), turned
the typing off for every column too (bug-858). Answers are PySpark 3.5.5's."""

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


TEXT_BY_STAR = {
    "SELECT INTERVAL '1' DAY AS x UNION ALL SELECT * FROM (SELECT '1 day' AS x)":
        [["INTERVAL '1' DAY"], ["1 day"]],
    "SELECT * FROM (SELECT 'a' AS x) UNION ALL SELECT INTERVAL '1' DAY": [["a"], ["INTERVAL '1' DAY"]],
    "SELECT INTERVAL '1' DAY AS x UNION ALL SELECT * FROM words": [["INTERVAL '1' DAY"], ["1 day"]],
    "SELECT INTERVAL '1' DAY AS x, 1 AS n UNION ALL SELECT * FROM (SELECT '1 day' AS x, 2 AS n)":
        [["INTERVAL '1' DAY", 1], ["1 day", 2]],
    "SELECT * FROM (SELECT INTERVAL '1' DAY AS x, count(*) AS n UNION ALL SELECT 'a', 1) ORDER BY x":
        [["INTERVAL '1' DAY", 1], ["a", 1]],
    "SELECT * FROM (SELECT INTERVAL '1' DAY AS x, t.* FROM (SELECT 1 AS y) t UNION ALL SELECT 'a', 2) ORDER BY x":
        [["INTERVAL '1' DAY", 1], ["a", 2]],
    "SELECT INTERVAL '1' DAY AS x EXCEPT SELECT * FROM (SELECT 'b' AS x)": [["INTERVAL '1' DAY"]],
    # count(*) before the interval: taken for a projected star, it hid the interval's column (bug-858)
    "SELECT count(*) AS n, INTERVAL '1' DAY AS x UNION ALL SELECT 1, 'a'": [[1, "INTERVAL '1' DAY"], [1, "a"]],
    # t.* giving two columns: not taken for a star, the widths (2 and 3) didn't match and nothing was typed
    "SELECT INTERVAL '1' DAY AS x, t.* FROM (SELECT 1 AS a, 2 AS b) t UNION ALL SELECT 'a', 1, 2":
        [["INTERVAL '1' DAY", 1, 2], ["a", 1, 2]],
}


@pytest.mark.parametrize("sql", list(TEXT_BY_STAR), ids=[q[:70] for q in TEXT_BY_STAR])
def test_spark_sql_writes_the_interval_as_spark_text(session, sql):
    assert _query(session, sql, "spark") == TEXT_BY_STAR[sql]


@pytest.mark.parametrize("sql", list(TEXT_BY_STAR), ids=[q[:70] for q in TEXT_BY_STAR])
def test_databricks_stops_as_spark(session, sql):
    got = _query(session, sql, "databricks")
    assert isinstance(got, str) and "[INCOMPATIBLE_COLUMN_TYPE]" in got and "interval day and string" in got, got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_a_number_by_a_star_beside_an_interval_stops_in_both(session, dialect):
    got = _query(session, "SELECT INTERVAL '1' DAY AS x UNION ALL SELECT * FROM (SELECT 5 AS x)", dialect)
    assert isinstance(got, str) and "[INCOMPATIBLE_COLUMN_TYPE]" in got and "Conversion Error" not in got, got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql, rows", [
    (("SELECT * FROM (SELECT INTERVAL '1' DAY AS x UNION ALL SELECT * FROM (SELECT INTERVAL '2' DAY AS x)) "
      "ORDER BY x"), 2),
    ("SELECT * FROM (SELECT 1 AS x, count(*) AS n UNION ALL SELECT 2, 3)", 2),
    ("SELECT * FROM words UNION ALL SELECT 'b'", 2),
])
def test_other_set_operations_with_a_star_still_answer(session, sql, rows, dialect):
    got = _query(session, sql, dialect)
    assert isinstance(got, list) and len(got) == rows, got
