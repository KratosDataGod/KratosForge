"""Spark SQL and Databricks SQL stop on a day-time beside a year-month interval where one of them comes from a
coalesce, nvl, greatest, least, if or CASE of its own, or from a subquery's or CTE's column (WR-1225, follow-up
to WR-1221 from the quality review of #4271; Spark stops on each with DATATYPE_MISMATCH.DATA_DIFF_TYPES).

The check saw only intervals written in the call itself: the inner call was untyped, and sqlglot types a
subquery's interval column only as INTERVAL, so coalesce(coalesce(INTERVAL '1' DAY, INTERVAL '1' HOUR),
INTERVAL '1' YEAR) answered 1 day and greatest(d, y) over a subquery 12 months. A table's or view's interval
column stays unknown: DuckDB keeps one interval type, so its family isn't known on this PC."""

from __future__ import annotations

import time

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

SUB = "(SELECT INTERVAL '1' DAY AS d, INTERVAL '2' HOUR AS h, INTERVAL '1' YEAR AS y, INTERVAL '3' MONTH AS m)"


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _run(session, sql, dialect):
    result = session.execute(CellRequest(sql, "sql", dialect))
    return result, (result.outputs[-1] if result.outputs else {})


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql", [
    "SELECT coalesce(coalesce(INTERVAL '1' DAY, INTERVAL '1' HOUR), INTERVAL '1' YEAR)",
    "SELECT greatest(least(INTERVAL '1' DAY, INTERVAL '2' DAY), INTERVAL '1' MONTH)",
    "SELECT coalesce(if(true, INTERVAL '1' DAY, NULL), INTERVAL '1' YEAR)",
    "SELECT coalesce(CASE WHEN true THEN INTERVAL '1' YEAR END, INTERVAL '1' HOUR)",
    "SELECT least(nvl(INTERVAL '1' YEAR, NULL), coalesce(NULL, INTERVAL '1' DAY))",
    f"SELECT coalesce(d, y) FROM {SUB}",
    f"SELECT greatest(m, h) FROM {SUB} AS s",
    f"WITH t AS {SUB} SELECT greatest(d, y) FROM t",
    f"SELECT coalesce(d, INTERVAL '1' YEAR) FROM (SELECT d FROM {SUB})",
])
def test_two_interval_families_stop(session, sql, dialect):
    result, output = _run(session, sql, dialect)
    assert result.status == "error", output
    assert "DATA_DIFF_TYPES" in output["evalue"]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("sql", [
    "SELECT coalesce(coalesce(INTERVAL '1' DAY, INTERVAL '1' HOUR), INTERVAL '30' MINUTE) = INTERVAL '1' DAY",
    "SELECT greatest(coalesce(INTERVAL '1' YEAR, NULL), INTERVAL '13' MONTH) = INTERVAL '13' MONTH",
    "SELECT coalesce(coalesce(NULL, NULL), INTERVAL '1' DAY) = INTERVAL '1' DAY",
    f"SELECT coalesce(d, h) = INTERVAL '1' DAY FROM {SUB}",
    f"WITH t AS {SUB} SELECT greatest(y, m) = INTERVAL '1' YEAR FROM t",
])
def test_one_family_still_answers(session, sql, dialect):
    result, output = _run(session, sql, dialect)
    assert result.status == "ok", output
    assert output["rows"] == [[True]]


def test_nested_coalesce_checks_in_linear_time(session):
    """Each level types its inner call once: 24 levels take about as long per level as 6."""
    def took(levels):
        inner = "INTERVAL '1' DAY"
        for _ in range(levels):
            inner = f"coalesce({inner}, INTERVAL '1' HOUR)"
        start = time.perf_counter()
        result, output = _run(session, f"SELECT coalesce({inner}, INTERVAL '1' YEAR)", "spark")
        assert result.status == "error" and "DATA_DIFF_TYPES" in output["evalue"], output
        return time.perf_counter() - start
    took(2)  # warm
    small, big = took(6), took(24)
    assert big < max(small, 0.05) * 4 * 3, (small, big)


def test_a_column_read_twice_per_level_is_typed_in_linear_time(session):
    """coalesce(d, d) AS d stacked n deep reads each level's projection once (Security, #4279): it doubled per
    level before, so 18 levels took seconds and 24 would take hours."""
    def took(levels):
        q = "SELECT INTERVAL '1' DAY AS d"
        for _ in range(levels):
            q = f"SELECT coalesce(d, d) AS d FROM ({q})"
        start = time.perf_counter()
        result, output = _run(session, f"SELECT coalesce(d, INTERVAL '1' YEAR) FROM ({q})", "spark")
        assert result.status == "error" and "DATA_DIFF_TYPES" in output["evalue"], output
        return time.perf_counter() - start
    took(2)  # warm
    small, big = took(5), took(20)
    assert big < max(small, 0.05) * 4 * 3, (small, big)
