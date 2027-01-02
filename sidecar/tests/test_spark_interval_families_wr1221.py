"""Spark SQL stops on a day-time beside a year-month interval in coalesce, nvl, CASE, if, greatest and least
(WR-1221, mutation batch 884; answers are PySpark 3.5.5's, ANSI off).

Spark has no common type for the two families, so it stops with DATATYPE_MISMATCH.DATA_DIFF_TYPES, as Databricks
SQL and array() here already did. These plain values were left to spark_branch_types, which doesn't type
intervals, so they answered with DuckDB's mixed interval: greatest(INTERVAL '1' DAY, INTERVAL '1' YEAR) gave 12
months."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code", [
    "coalesce(INTERVAL '1' DAY, INTERVAL '1' YEAR)",
    "CASE WHEN true THEN INTERVAL '1' DAY ELSE INTERVAL '1' YEAR END",
    "greatest(INTERVAL '1' DAY, INTERVAL '1' YEAR)",
    "least(INTERVAL '1' DAY, INTERVAL '1' YEAR)",
    "if(true, INTERVAL '2' MONTH, INTERVAL '3' HOUR)",
    "nvl(INTERVAL '1' DAY, INTERVAL '1' YEAR)",
])
def test_two_interval_families_stop(session, code, dialect):
    result = session.execute(CellRequest(f"SELECT {code} AS g", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "error", output
    assert "DATA_DIFF_TYPES" in output["evalue"]


@pytest.mark.parametrize("code, want", [
    (("coalesce(INTERVAL '1' DAY, INTERVAL '2' HOUR) = INTERVAL '1' DAY, "
     "greatest(INTERVAL '1' YEAR, INTERVAL '13' MONTH) = INTERVAL '13' MONTH"), ["True", "True"]),
    ("coalesce(NULL, INTERVAL '1' DAY) = INTERVAL '1' DAY, least(INTERVAL '1' DAY, INTERVAL '2' DAY) = INTERVAL '1' DAY",
     ["True", "True"]),
])
def test_one_family_still_answers(session, code, want):
    result = session.execute(CellRequest(f"SELECT {code}", "sql", "spark"))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output
    assert [str(v) for v in output["rows"][0]] == want
