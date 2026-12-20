"""WR-1062: Spark SQL run by the DuckDB engine types CASE, if, coalesce, nvl, nvl2 and UNION with text among numbers
as a notebook's spark.sql does, as Spark's TypeCoercion does with ANSI mode off: the result is a STRING. The engine
skipped that step for Spark SQL (only Databricks SQL had it, WR-933), so DuckDB kept the number's own type:
CASE WHEN false THEN 1 ELSE '2.5' END was 3 where Spark gives '2.5', and a mix Spark stops on (true beside 1)
answered.

Expected values: tests/fixtures/spark_text_branches.json, captured from Apache Spark 3.5.3 (local[1], ANSI off,
as Fabric) as repr() of each value.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import SessionConfig

CASES = json.loads(
    (Path(__file__).parent / "fixtures" / "spark_text_branches.json").read_text(
        encoding="utf-8"
    )
)
SETUP = (
    "CREATE OR REPLACE TEMP VIEW kf_t AS SELECT * FROM VALUES (CAST(NULL AS DECIMAL(5,2)), CAST(NULL AS INT), "
    "'1.234', CAST(NULL AS DOUBLE), CAST(NULL AS SMALLINT)), (CAST(1.5 AS DECIMAL(5,2)), 7, '3000000000', 2.5D, "
    "CAST(3 AS SMALLINT)) AS t(d, i, s, f, h)"
)


@pytest.fixture(scope="module")
def session():
    s = local_sql.DuckDBSession(SessionConfig("spark-text-branches"))
    s._con.execute(s._sql(SETUP, "spark"))
    yield s
    s.close()


def _value(text: str):
    return eval(text, {"Decimal": Decimal})  # noqa: S307 - our own fixture


@pytest.mark.parametrize("query", list(CASES), ids=[q[7:60] for q in CASES])
def test_as_spark_with_ansi_off(session, query):
    want = CASES[query]
    if "error" in want:
        with pytest.raises(local_sql.Unsupported, match=want["error"]):
            session._sql(query, "spark")
        return
    got = session._con.sql(session._sql(query, "spark")).fetchall()
    assert [list(r) for r in got] == [[_value(v) for v in row] for row in want["rows"]]


def test_databricks_sql_keeps_its_ansi_types(session):
    """Databricks SQL still gives the ANSI result (WR-933): a whole number with text is a BIGINT."""
    got = session._con.sql(
        session._sql("SELECT coalesce(i, '8') AS v FROM kf_t", "databricks")
    ).fetchall()
    assert got == [(8,), (7,)]


@pytest.mark.parametrize("op", ["UNION ALL", "INTERSECT", "EXCEPT"])
def test_a_set_operation_spark_stops_on_keeps_its_own_error_class(session, op):
    """Spark 3.5.3 stops on a boolean beside text in a set operation with INCOMPATIBLE_COLUMN_TYPE, not the
    DATATYPE_MISMATCH a CASE or coalesce gives (Second on #4084)."""
    with pytest.raises(local_sql.Unsupported, match=r"\[INCOMPATIBLE_COLUMN_TYPE\]"):
        session._sql(f"SELECT true AS x {op} SELECT 'a'", "spark")
