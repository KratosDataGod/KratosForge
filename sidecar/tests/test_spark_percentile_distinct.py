"""WR-366: median(DISTINCT x) and percentile(DISTINCT x, p) were a parser error on this PC for any x: Spark's cast
to DOUBLE before a percentile (WR-172) was put around DISTINCT x itself. Each value inside the DISTINCT is cast now.
Each expected value below was run in Apache Spark 3.5.5 (pyspark, local) on the same rows. An INTERVAL still goes
through the interval percentile (WR-178), and on Databricks a VARIANT still stops by name (WR-358)."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = ("CREATE TABLE t AS SELECT * FROM VALUES "
         "(1, CAST(1 AS DECIMAL(10,0)), INTERVAL '1' DAY, INTERVAL '1' MONTH), "
         "(1, CAST(1 AS DECIMAL(10,0)), INTERVAL '1' DAY, INTERVAL '1' MONTH), "
         "(3, CAST(4 AS DECIMAL(10,0)), INTERVAL '3' DAY, INTERVAL '4' MONTH), "
         "(NULL, NULL, NULL, NULL) AS t(n, d, i, m)")


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    run.dialect = request.param  # type: ignore[attr-defined]
    assert not str(run(TABLE)).startswith("error")
    yield run
    session.close()


@pytest.mark.parametrize("code, want", [
    ("median(DISTINCT n)", 2.0),  # 1 and 3; median(n) is 1.0
    ("percentile(DISTINCT n, 0.5)", 2.0),
    ("percentile(DISTINCT n, 0.5, 1)", 2.0),
    ("median(DISTINCT d)", 2.5),  # a decimal, read as doubles
    ("median(DISTINCT n) FILTER (WHERE n > 0)", 2.0),
    ("median(n)", 1.0),  # unchanged
])
def test_a_distinct_percentile_matches_spark(run, code, want):
    assert run(f"SELECT {code} FROM t") == [[want]]


def test_a_distinct_percentile_of_a_list(run):
    assert str(run("SELECT percentile(DISTINCT n, array(0.25, 0.75)) FROM t")[0][0]) == "[1.5, 2.5]"


@pytest.mark.parametrize("code, want", [
    ("median(DISTINCT i)", "days=2"),  # 1 and 3 days
    ("percentile(DISTINCT m, 0.5)", "months=2"),  # 1 and 4 months: 2.5, cut toward zero as Spark does
])
def test_a_distinct_percentile_of_intervals(run, code, want):
    got = str(run(f"SELECT {code} FROM t"))
    assert want in got and "error" not in got, got


def test_a_distinct_variant_stops_on_databricks(run):
    run("CREATE OR REPLACE TABLE j AS SELECT parse_json(c) AS v FROM VALUES ('1'), ('2'), ('3') AS j(c)")
    got = run("SELECT median(DISTINCT v) FROM j")
    if run.dialect == "databricks":  # type: ignore[attr-defined]
        assert "median() can't order a VARIANT value on this PC" in str(got)
        assert run("SELECT median(DISTINCT v::double) FROM j") == [[2.0]]
    else:
        assert got == [[2.0]]
