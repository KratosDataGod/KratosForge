"""WR-984: a FLOAT compared with a decimal or a double is compared as a DOUBLE in Spark, in every way a query can
compare it: a simple CASE f WHEN 0.1, decode(f, 0.1, ...), f IN (SELECT 0.1), nullif(f, 0.1) and
array_contains(array_of_floats, 0.1). So CAST(0.1 AS FLOAT) never equals 0.1 there. DuckDB compared them as FLOATs
and found them equal. Databricks SQL (ANSI on) also compares a FLOAT with text as a DOUBLE, and types
coalesce(f, 'x') as a DOUBLE. Answers are PySpark 3.5.5's, with spark.sql.ansi.enabled false for Spark SQL and
true for Databricks SQL. A cell's rows come back as text, as Spark's str() of each value."""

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
    ('spark', "CASE f WHEN 0.1 THEN 'y' ELSE 'n' END AS a FROM t", 'n'),
    ('spark', "CASE f WHEN d THEN 'y' ELSE 'n' END AS a FROM t", 'n'),
    ('spark', "CASE f WHEN 1 THEN 'y' ELSE 'n' END AS a FROM t", 'n'),
    ('spark', 'CAST(f IN (SELECT 0.1) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(f IN (SELECT d FROM t) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(nullif(f, 0.1) AS STRING) AS a FROM t', '0.1'),
    ('spark', 'CAST(nullif(f, d) AS STRING) AS a FROM t', '0.1'),
    ('spark', 'CAST(array_contains(array(f), 0.1) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(array_contains(af, 0.1) AS STRING) AS a FROM t', 'false'),
    ('spark', "CAST(coalesce(f, 'x') AS STRING) AS a FROM t", '0.1'),
    ('spark', "CAST(nvl(f, 'x') AS STRING) AS a FROM t", '0.1'),
    ('spark', "CAST(if(true, f, 'x') AS STRING) AS a FROM t", '0.1'),
    ('spark', "CAST(array(f, 'x') AS STRING) AS a FROM t", '[0.1, x]'),
    ('spark', "CAST(CASE WHEN true THEN f ELSE 'x' END AS STRING) AS a FROM t", '0.1'),
    ('spark', "CAST(coalesce(CAST(0.1 AS FLOAT), 'x') AS STRING) AS a FROM t", '0.1'),
    ('spark', 'CAST(nvl2(f, 0.1, 0.2) AS STRING) AS a FROM t', '0.1'),
    ('spark', "CAST(decode(f, 0.1, 'y', 'n') AS STRING) AS a FROM t", 'n'),
    ('databricks', "CASE f WHEN 0.1 THEN 'y' ELSE 'n' END AS a FROM t", 'n'),
    ('databricks', "CASE f WHEN d THEN 'y' ELSE 'n' END AS a FROM t", 'n'),
    ('databricks', "CASE f WHEN 1 THEN 'y' ELSE 'n' END AS a FROM t", 'n'),
    ('databricks', 'CAST(f IN (SELECT 0.1) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f IN (SELECT d FROM t) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(nullif(f, 0.1) AS STRING) AS a FROM t', '0.1'),
    ('databricks', 'CAST(nullif(f, d) AS STRING) AS a FROM t', '0.1'),
    ('databricks', 'CAST(array_contains(array(f), 0.1) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(array_contains(af, 0.1) AS STRING) AS a FROM t', 'false'),
    ('databricks', "CAST(coalesce(f, 'x') AS STRING) AS a FROM t", '0.10000000149011612'),
    ('databricks', "typeof(coalesce(f, 'x')) AS a FROM t", 'double'),
    ('databricks', "CAST(nvl(f, 'x') AS STRING) AS a FROM t", '0.10000000149011612'),
    ('databricks', "CAST(if(true, f, 'x') AS STRING) AS a FROM t", '0.10000000149011612'),
    ('databricks', "CAST(CASE WHEN true THEN f ELSE 'x' END AS STRING) AS a FROM t", '0.10000000149011612'),
    ('databricks', "CAST(coalesce(CAST(0.1 AS FLOAT), 'x') AS STRING) AS a FROM t", '0.10000000149011612'),
    ('databricks', 'CAST(nvl2(f, 0.1, 0.2) AS STRING) AS a FROM t', '0.1'),
    ('databricks', "CAST(decode(f, 0.1, 'y', 'n') AS STRING) AS a FROM t", 'n'),
    ('spark', 'typeof(nullif(f, 0.1)) AS a FROM t', 'float'),
    ('spark', 'CAST(nullif(f, 0.2) AS STRING) AS a FROM t', '0.1'),
    ('spark', 'CAST(nullif(d, f) AS STRING) AS a FROM t', '0.1'),
    ('spark', 'typeof(nullif(d, f)) AS a FROM t', 'decimal(2,1)'),
    ('spark', 'CAST(nullif(0.1D, f) AS STRING) AS a FROM t', '0.1'),
    ('spark', "CAST(transform(af, x -> CASE x WHEN 0.1 THEN 'y' ELSE 'n' END) AS STRING) AS a FROM t", '[n]'),
    ('spark', 'CAST(transform(af, x -> nullif(x, 0.1)) AS STRING) AS a FROM t', '[0.1]'),
    ('spark', 'CAST(array_contains(af, d) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(array_contains(array(0.1D), f) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(array_contains(af, CAST(0.1 AS FLOAT)) AS STRING) AS a FROM t', 'true'),
    ('spark', 'CAST(f IN (SELECT f FROM t) AS STRING) AS a FROM t', 'true'),
    ('spark', 'CAST(d IN (SELECT f FROM t) AS STRING) AS a FROM t', 'false'),
    ('spark', "CAST(decode(f, 1, 'a', 0.1, 'y', 'n') AS STRING) AS a FROM t", 'n'),
    ('spark', "CAST(decode(f, 0.1, 'y') AS STRING) AS a FROM t", 'None'),
    ('spark', "CASE f WHEN 0.1 THEN 'y' WHEN 0.1D THEN 'z' ELSE 'n' END AS a FROM t", 'n'),
    ('spark', "CASE f WHEN '0.1' THEN 'y' ELSE 'n' END AS a FROM t", 'y'),
    ('spark', "CASE 0.1 WHEN f THEN 'y' ELSE 'n' END AS a FROM t", 'n'),
    ('spark', 'count(*) AS a FROM t WHERE f IN (SELECT d FROM t)', '0'),
    ('spark', "CAST(coalesce(f, 'x') AS STRING) AS a FROM t", '0.1'),
    ('spark', "length(coalesce(f, 'x')) AS a FROM t", '3'),
    ('spark', 'count(*) AS a FROM t WHERE nullif(f, 0.1) IS NULL', '0'),
    ('databricks', 'typeof(nullif(f, 0.1)) AS a FROM t', 'float'),
    ('databricks', 'CAST(nullif(f, 0.2) AS STRING) AS a FROM t', '0.1'),
    ('databricks', 'CAST(nullif(d, f) AS STRING) AS a FROM t', '0.1'),
    ('databricks', 'typeof(nullif(d, f)) AS a FROM t', 'decimal(2,1)'),
    ('databricks', 'CAST(nullif(0.1D, f) AS STRING) AS a FROM t', '0.1'),
    ('databricks', "CAST(transform(af, x -> CASE x WHEN 0.1 THEN 'y' ELSE 'n' END) AS STRING) AS a FROM t", '[n]'),
    ('databricks', 'CAST(transform(af, x -> nullif(x, 0.1)) AS STRING) AS a FROM t', '[0.1]'),
    ('databricks', 'CAST(array_contains(af, d) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(array_contains(array(0.1D), f) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(array_contains(af, CAST(0.1 AS FLOAT)) AS STRING) AS a FROM t', 'true'),
    ('databricks', 'CAST(f IN (SELECT f FROM t) AS STRING) AS a FROM t', 'true'),
    ('databricks', 'CAST(d IN (SELECT f FROM t) AS STRING) AS a FROM t', 'false'),
    ('databricks', "CAST(decode(f, 1, 'a', 0.1, 'y', 'n') AS STRING) AS a FROM t", 'n'),
    ('databricks', "CAST(decode(f, 0.1, 'y') AS STRING) AS a FROM t", 'None'),
    ('databricks', "CASE f WHEN 0.1 THEN 'y' WHEN 0.1D THEN 'z' ELSE 'n' END AS a FROM t", 'n'),
    ('databricks', "CASE f WHEN '0.1' THEN 'y' ELSE 'n' END AS a FROM t", 'n'),
    ('databricks', "CASE 0.1 WHEN f THEN 'y' ELSE 'n' END AS a FROM t", 'n'),
    ('databricks', 'count(*) AS a FROM t WHERE f IN (SELECT d FROM t)', '0'),
    ('databricks', "CAST(coalesce(f, 'x') AS STRING) AS a FROM t", '0.10000000149011612'),
    ('databricks', "length(coalesce(f, 'x')) AS a FROM t", '19'),
    ('databricks', 'count(*) AS a FROM t WHERE nullif(f, 0.1) IS NULL', '0'),
    # #4019 review: an aliased value in an IN subquery; a CASE that is both a compare and a branch
    ('spark', 'CAST(d IN (SELECT f AS g FROM t) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(d IN (SELECT max(f) AS m FROM t) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(0.1 IN (SELECT f g FROM t) AS STRING) AS a FROM t', 'false'),
    ('spark', 'CAST(f IN (SELECT d AS e FROM t) AS STRING) AS a FROM t', 'false'),
    ('spark', 'typeof(CASE f WHEN 0.1 THEN 0.5 ELSE f END) AS a FROM t', 'double'),
    ('spark', 'CAST(CASE f WHEN 0.1 THEN 0.5 ELSE f END AS STRING) AS a FROM t', '0.10000000149011612'),
    ('databricks', 'CAST(d IN (SELECT f AS g FROM t) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(d IN (SELECT max(f) AS m FROM t) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(0.1 IN (SELECT f g FROM t) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'CAST(f IN (SELECT d AS e FROM t) AS STRING) AS a FROM t', 'false'),
    ('databricks', 'typeof(CASE f WHEN 0.1 THEN 0.5 ELSE f END) AS a FROM t', 'double'),
    ('databricks', 'CAST(CASE f WHEN 0.1 THEN 0.5 ELSE f END AS STRING) AS a FROM t', '0.10000000149011612'),
]


@pytest.mark.parametrize(("dialect", "query", "want"), CASES)
def test_float_compares_as_spark(session, dialect, query, want):
    result = session.execute(CellRequest(f"SELECT {query}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output.get("evalue")
    rows = output["rows"]
    assert len(rows) == 1 and str(rows[0][0]) == want, rows


@pytest.mark.parametrize("dialect", ("spark", "databricks"))
def test_array_position_of_a_float_array_and_a_decimal_still_stops(session, dialect):
    # Spark refuses it (ARRAY_FUNCTION_DIFF_TYPES); the new array_contains rule leaves it alone
    result = session.execute(CellRequest("SELECT array_position(af, 0.1) FROM t", "sql", dialect))
    assert result.status != "ok"
