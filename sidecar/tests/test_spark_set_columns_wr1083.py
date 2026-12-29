"""WR-1083: a UNION, INTERSECT or EXCEPT column with no text was typed by DuckDB (Mutation batch 864). Databricks
SQL answered a day interval beside a year interval, and true UNION 1, where Spark stops; an interval beside a
number, a boolean or a date ended on DuckDB's raw "Conversion Error". Spark SQL gave true UNION 1 as 1 and 1, and
1.5 UNION 10L as decimal(20,1) where Spark gives decimal(21,1). Answers are PySpark 3.5.5's."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _query(session, sql, dialect):
    result = session.execute(CellRequest(sql, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return [list(row) for row in output["rows"]]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql", [
    "SELECT c FROM (SELECT INTERVAL '1' DAY c UNION ALL SELECT INTERVAL '1' YEAR)",
    "SELECT c FROM (SELECT INTERVAL '1' DAY c UNION ALL SELECT 1)",
    "SELECT c FROM (SELECT INTERVAL '1' DAY c UNION ALL SELECT true)",
    "SELECT c FROM (SELECT INTERVAL '1' DAY c UNION ALL SELECT DATE'2024-01-01')",
    "SELECT c FROM (SELECT INTERVAL '1' MONTH c INTERSECT SELECT INTERVAL '1' HOUR)",
    "SELECT typeof(c), CAST(c AS STRING) FROM (SELECT true c UNION ALL SELECT 1)",
    "SELECT c FROM (SELECT DATE'2024-01-01' c UNION ALL SELECT 1)",
])
def test_a_column_spark_has_no_type_for_stops(session, sql, dialect):
    got = _query(session, sql, dialect)
    assert isinstance(got, str) and "INCOMPATIBLE_COLUMN_TYPE" in got and "Conversion Error" not in got, got


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql, want", [
    ("SELECT typeof(c) FROM (SELECT 1.5 c UNION ALL SELECT 10L)", [["decimal(21,1)"], ["decimal(21,1)"]]),
    ("SELECT typeof(c) FROM (SELECT 1.5 c UNION ALL SELECT 10L UNION ALL SELECT 2.25)",
     [["decimal(22,2)"]] * 3),
    ("SELECT count(*) FROM (SELECT INTERVAL '1' DAY c UNION ALL SELECT INTERVAL '2' HOUR)", [[2]]),
    ("SELECT count(*) FROM (SELECT INTERVAL '1' YEAR c UNION ALL SELECT INTERVAL '2' MONTH)", [[2]]),
    ("SELECT typeof(c) FROM (SELECT true c UNION ALL SELECT false)", [["boolean"], ["boolean"]]),
])
def test_columns_spark_has_a_type_for_answer(session, sql, want, dialect):
    assert _query(session, sql, dialect) == want
