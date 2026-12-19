"""WR-995: CASE, if, coalesce, nvl and array() with a number beside text that isn't a literal (a STRING column)
stopped with DuckDB's "Cannot mix values of type INTEGER and VARCHAR". Spark SQL (ANSI off) types them as text,
as a notebook's spark.sql does here; Databricks SQL (ANSI on) gives the text the number's type (a whole number
bigint, else double), so text that isn't one stops (CAST_INVALID_INPUT) where it is read. Spark SQL's
coalesce(i, 'x') was an int; it is text now too. Answers are PySpark 3.5.5's."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE TABLE t AS SELECT CAST(0.1 AS FLOAT) AS f, 3 AS i, "
                                "CAST(0.1 AS DECIMAL(2,1)) AS d, '0.1' AS s", "sql", "spark"))
    yield session
    session.close()


def _run(session, code, dialect):
    result = session.execute(CellRequest(f"SELECT {code} AS a FROM t", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output["rows"][0][0]


@pytest.mark.parametrize("code, want", [
    ("coalesce(i, s)", "3"), ("typeof(coalesce(i, s))", "string"), ("coalesce(f, s)", "0.1"),
    ("typeof(coalesce(f, s))", "string"), ("coalesce(d, s)", "0.1"), ("typeof(coalesce(d, s))", "string"),
    ("CASE WHEN true THEN i ELSE s END", "3"), ("CASE WHEN true THEN f ELSE s END", "0.1"),
    ("if(true, i, s)", "3"), ("nvl(i, s)", "3"), ("coalesce(CAST(NULL AS INT), s)", "0.1"),
    ("coalesce(NULL, 'a', i)", "a"), ("CASE WHEN false THEN i ELSE 'x' END", "x"),
    ("CAST(array(i, s) AS STRING)", "[3, 0.1]"), ("typeof(array(i, s))", "array<string>"),
])
def test_spark_sql_number_beside_text_is_text(session, code, want):
    assert _run(session, code, "spark") == want


@pytest.mark.parametrize("code, want", [
    ("coalesce(i, s)", 3), ("typeof(coalesce(i, s))", "bigint"), ("coalesce(f, s)", 0.10000000149011612),
    ("typeof(coalesce(f, s))", "double"), ("typeof(coalesce(d, s))", "double"),
    ("CASE WHEN true THEN i ELSE s END", 3), ("if(true, i, s)", 3), ("nvl(i, s)", 3),
    ("coalesce(i, 'a')", 3), ("coalesce(i, '0.1')", 3), ("typeof(array(i, s))", "array<bigint>"),
    ("CAST(array(1, '2') AS STRING)", "[1, 2]"),
])
def test_databricks_number_beside_text_takes_the_number_type(session, code, want):
    assert _run(session, code, "databricks") == want


@pytest.mark.parametrize("code, value, to", [
    ("coalesce(CAST(NULL AS INT), s)", "0.1", "BIGINT"), ("coalesce(NULL, 'a', i)", "a", "BIGINT"),
    ("CASE WHEN false THEN i ELSE 'x' END", "x", "BIGINT"), ("CAST(array(i, s) AS STRING)", "0.1", "BIGINT"),
    ("CAST(array(1, '1.5') AS STRING)", "1.5", "BIGINT"),
])
def test_databricks_text_that_isnt_the_number_stops(session, code, value, to):
    got = _run(session, code, "databricks")
    assert isinstance(got, str) and f"[CAST_INVALID_INPUT] The value '{value}'" in got and f'"{to}"' in got, got
