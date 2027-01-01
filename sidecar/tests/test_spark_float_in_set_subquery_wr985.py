"""WR-985: a FLOAT compared with the values of a subquery that is a UNION, INTERSECT or EXCEPT is compared as a
DOUBLE, as Spark compares it, so CAST(0.1 AS FLOAT) IN (SELECT 0.1 UNION ALL SELECT 0.2) is false. WR-984 widened a
plain SELECT subquery only, and each SELECT of a set operation kept DuckDB's FLOAT compare (true). Other set-shaped
right sides (a CTE, a SELECT from VALUES, EXISTS, a scalar subquery) already answered as Spark and are pinned here.
Answers are PySpark 3.5.5's, with spark.sql.ansi.enabled false for Spark SQL and true for Databricks SQL."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest(
        "CREATE TABLE t AS SELECT CAST(0.1 AS FLOAT) f, 3 i, CAST(0.1 AS DECIMAL(2,1)) d, '0.1' s, "
        "array(CAST(0.1 AS FLOAT)) af", "sql", "spark"))
    yield session
    session.close()


CASES = [
    ('spark', 'CAST(f IN (SELECT 0.1 UNION ALL SELECT 0.2) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(f IN (SELECT 0.1 UNION SELECT 0.2) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(f IN (SELECT d FROM t UNION ALL SELECT d FROM t) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(f IN (SELECT 0.1 INTERSECT SELECT 0.1) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(f IN (SELECT 0.1 EXCEPT SELECT 0.2) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(f IN (SELECT * FROM VALUES (0.1), (0.2)) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(f IN (SELECT x FROM VALUES (0.1) AS v(x)) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(f IN (WITH c AS (SELECT 0.1 x) SELECT x FROM c) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(EXISTS (SELECT 1 FROM t u WHERE u.d = t.f) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(f IN (SELECT (SELECT 0.1)) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(d IN (SELECT f FROM t UNION ALL SELECT f FROM t) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(f IN (SELECT 0.1 UNION ALL SELECT f FROM t) AS STRING) AS a FROM t', 'true'),
    ('spark', 'CAST(f NOT IN (SELECT 0.1 UNION ALL SELECT 0.2) AS STRING) AS a FROM t', 'true'),
    ('spark', 'count(*) AS a FROM t WHERE f IN (SELECT d FROM t UNION SELECT 0.5)', '0'),
    ('spark', 'CAST(f = (SELECT 0.1) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(f = (SELECT max(d) FROM t) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f IN (SELECT 0.1 UNION ALL SELECT 0.2) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f IN (SELECT 0.1 UNION SELECT 0.2) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f IN (SELECT d FROM t UNION ALL SELECT d FROM t) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f IN (SELECT 0.1 INTERSECT SELECT 0.1) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f IN (SELECT 0.1 EXCEPT SELECT 0.2) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f IN (SELECT * FROM VALUES (0.1), (0.2)) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f IN (SELECT x FROM VALUES (0.1) AS v(x)) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f IN (WITH c AS (SELECT 0.1 x) SELECT x FROM c) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(EXISTS (SELECT 1 FROM t u WHERE u.d = t.f) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f IN (SELECT (SELECT 0.1)) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(d IN (SELECT f FROM t UNION ALL SELECT f FROM t) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f IN (SELECT 0.1 UNION ALL SELECT f FROM t) AS STRING) AS a FROM t', 'true'),
    ('databricks', 'CAST(f NOT IN (SELECT 0.1 UNION ALL SELECT 0.2) AS STRING) AS a FROM t', 'true'),
    ('databricks', 'count(*) AS a FROM t WHERE f IN (SELECT d FROM t UNION SELECT 0.5)', '0'),
    ('databricks', 'CAST(f = (SELECT 0.1) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f = (SELECT max(d) FROM t) AS STRING) AS a FROM t', 'false'),
    # #4020 review: each side of the set operation in parentheses
    ('spark', 'CAST(d IN ((SELECT f FROM t) UNION (SELECT f FROM t)) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(f IN ((SELECT 0.1) UNION ALL (SELECT 0.2)) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(d IN ((SELECT f FROM t) UNION (SELECT f FROM t)) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f IN ((SELECT 0.1) UNION ALL (SELECT 0.2)) AS STRING) AS a FROM t', 'false'),
]


@pytest.mark.parametrize(("dialect", "query", "want"), CASES)
def test_float_in_a_set_subquery_compares_as_spark(session, dialect, query, want):
    result = session.execute(CellRequest(f"SELECT {query}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output.get("evalue")
    rows = output["rows"]
    assert len(rows) == 1 and str(rows[0][0]) == want, rows
