"""WR-1084: Spark SQL pmod with a literal divisor typed it as an int (pmod(d, 2) was decimal(5,2) for a
decimal(5,2) d, Spark's is decimal(3,2): the literal 2 is decimal(1,0)). The parentheses holding pmod's read-once
mark (#4045) hid the literal from the guard that gives a % 0 NULL, which wrapped it in NULLIF. Databricks SQL
already typed it as Spark does. Answers are PySpark 3.5.5's."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE TABLE t AS SELECT CAST(7.25 AS DECIMAL(5,2)) AS d, 2 AS i, "
                                "CAST(-7.25 AS DECIMAL(5,2)) AS m", "sql", "spark"))
    yield session
    session.close()


def _value(session, code, dialect):
    result = session.execute(CellRequest(f"SELECT {code} AS a FROM t", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return output["rows"][0][0]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code, want", [
    ("typeof(pmod(d, 2))", "decimal(3,2)"),
    ("typeof(pmod(7.25, 2.5))", "decimal(3,2)"),
    ("typeof(pmod(d, i))", "decimal(5,2)"),
    ("typeof(pmod(d, CAST(2.5 AS DECIMAL(3,2))))", "decimal(3,2)"),
    ("CAST(pmod(m, 2) AS STRING)", "0.75"),
    ("CAST(pmod(d, 2) AS STRING)", "1.25"),
])
def test_pmod_with_a_literal_takes_spark_type(session, code, want, dialect):
    assert _value(session, code, dialect) == want


def test_spark_sql_pmod_by_zero_is_still_null(session):
    assert _value(session, "pmod(d, 0)", "spark") is None
    assert _value(session, "pmod(d, 0.0)", "spark") is None
