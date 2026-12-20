"""Kill tests for engines/local_sql.py (docs/quality/mutation/batch-848.md).

A cell's SQL takes Spark's decimal result types with ANSI off in Spark SQL and with ANSI on in Databricks SQL:
a sum of decimals past DECIMAL(38, 0) is NULL in Spark SQL and stops with ARITHMETIC_OVERFLOW in Databricks SQL,
as PySpark 3.5 answers with spark.sql.ansi.enabled false and true.
"""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

_SUM = ("SELECT sum(c) AS a FROM VALUES (CAST(99999999999999999999999999999999999999 AS DECIMAL(38, 0))), "
        "(CAST(1 AS DECIMAL(38, 0))) AS t(c)")


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def test_a_decimal_sum_past_its_type_is_null_in_spark_sql(session):
    result = session.execute(CellRequest(_SUM, "sql", "spark"))
    assert result.status == "ok", result.outputs
    assert result.outputs[-1]["rows"] == [[None]]


def test_a_decimal_sum_past_its_type_stops_in_databricks_sql(session):
    result = session.execute(CellRequest(_SUM, "sql", "databricks"))
    assert result.status == "error"
    assert "[ARITHMETIC_OVERFLOW] Overflow in sum of decimals" in str(result.outputs[-1].get("evalue"))
