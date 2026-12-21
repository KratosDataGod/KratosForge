"""Databricks SQL widens decimals past 38 digits as Spark 4 does: the whole digits are kept (WR-1065).

A BIGINT beside a decimal(38, 20) in coalesce, CASE, if, nvl, array or a UNION needs 20 whole digits and 20
places. Spark 3.5 (as Fabric runs Spark SQL) keeps the places, decimal(38, 20), so 9223372036854775807 doesn't
fit: NULL with ANSI off, and coalesce(l, d) then gave d's 1.5. Spark 4 (DecimalType.boundedPreferIntegralDigits),
as current Databricks runtimes run, keeps the whole digits instead: decimal(38, 18). Here Databricks SQL gave
1.5, NULL or a DuckDB conversion error. Expected values were read from PySpark 4.0.1 (ANSI on); Spark SQL keeps
Spark 3.5's types, read from PySpark 3.5.3.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import SessionConfig

SETUP = (
    "CREATE OR REPLACE TEMP VIEW kf_w AS SELECT CAST(9223372036854775807 AS BIGINT) l, "
    "CAST(1.5 AS DECIMAL(38,20)) d, CAST(7 AS INT) i, CAST(0.5 AS DECIMAL(38,30)) e"
)
BIG = Decimal("9223372036854775807.000000000000000000")

CASES = [
    ("SELECT coalesce(l, d) FROM kf_w", [(BIG,)]),
    ("SELECT CASE WHEN l > 0 THEN l ELSE d END FROM kf_w", [(BIG,)]),
    ("SELECT typeof(coalesce(l, d)) FROM kf_w", [("decimal(38,18)",)]),
    ("SELECT array(l, d) FROM kf_w", [([BIG, Decimal("1.500000000000000000")],)]),
    ("SELECT typeof(array(i, e)) FROM kf_w", [("array<decimal(38,28)>",)]),
    (
        "SELECT x FROM (SELECT l AS x FROM kf_w UNION ALL SELECT d FROM kf_w) ORDER BY x",
        [(Decimal("1.500000000000000000"),), (BIG,)],
    ),
    (
        "SELECT if(i > 0, i, e) FROM kf_w",
        [(Decimal("7.0000000000000000000000000000"),)],
    ),
    ("SELECT nvl(d, l) FROM kf_w", [(Decimal("1.500000000000000000"),)]),
]


@pytest.fixture(scope="module")
def session():
    s = local_sql.DuckDBSession(SessionConfig("databricks-decimal-widening"))
    s._con.execute(s._sql(SETUP, "databricks"))
    yield s
    s.close()


@pytest.mark.parametrize(("query", "rows"), CASES, ids=[q[7:48] for q, _ in CASES])
def test_databricks_sql_keeps_the_whole_digits_as_spark_4(session, query, rows):
    assert session._con.sql(session._sql(query, "databricks")).fetchall() == rows


def test_spark_sql_keeps_spark_3_5s_scale(session):
    got = session._con.sql(
        session._sql(
            "SELECT typeof(coalesce(l, d)), typeof(array(i, e)) FROM kf_w", "spark"
        )
    ).fetchall()
    assert got == [("decimal(38,20)", "array<decimal(38,30)>")]  # PySpark 3.5.3
