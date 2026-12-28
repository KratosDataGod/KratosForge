"""Kill tests for spark_aggregates.py (docs/quality/mutation/batch-796.md).

The interval percentile (WR-178) finds the column a median or percentile reads inside a call, not
only a bare column: a CASE with no ELSE, and a call with one argument after its first. Expected
values are Spark's (the median of 3 and 5 days is 4 days; of 1 and 3 days, 2 days; NULLs are skipped).
"""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module", params=["spark", "databricks"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run("CREATE TABLE t AS SELECT * FROM VALUES (1, INTERVAL '1' DAY), (3, INTERVAL '3' DAY), "
                       "(5, INTERVAL '5' DAY) AS t(n, i)")).startswith("error")
    yield run
    session.close()


@pytest.mark.parametrize("code", [
    "median(CASE WHEN n > 1 THEN i END)",
    "percentile(CASE WHEN n > 1 THEN i END, 0.5)",
])
def test_a_percentile_of_a_case_without_else_reads_its_interval(run, code):
    got = str(run(f"SELECT {code} FROM t"))
    assert "days=4" in got and "error" not in got, got


@pytest.mark.parametrize("code", [
    "median(coalesce(i, i))",
    "percentile(coalesce(i, i), 0.5)",
    "percentile_cont(0.5) WITHIN GROUP (ORDER BY coalesce(i, i))",
])
def test_a_percentile_of_a_call_with_two_arguments_reads_its_interval(run, code):
    got = str(run(f"SELECT {code} FROM t WHERE n < 5"))
    assert "days=2" in got and "error" not in got, got
