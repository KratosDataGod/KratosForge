"""WR-371: Spark stops on a percentile, percentile_approx, approx_percentile, percentile_cont or percentile_disc whose
percentage is outside 0.0 to 1.0, NULL, or read from a column (checked against Apache Spark 3.5.5). DuckDB answered a
negative percentage as one from the top (percentile(n, -0.1) gave 3.6) and stopped on the rest with its own binder
error. They now stop by name, in SQL cells, spark.sql and F.expr, and F.percentile_approx as F.percentile does."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run("CREATE TABLE t (n INT); INSERT INTO t VALUES (1), (2), (4)")).startswith("error")
    yield run
    session.close()


@pytest.mark.parametrize("code, start", [
    ("SELECT percentile(n, 1.5) FROM t", "percentile() takes a percentage from 0.0 to 1.0, and this call gives it 1.5,"),
    ("SELECT percentile(n, -0.1) FROM t", "percentile() takes a percentage from 0.0 to 1.0, and this call gives it -0.1,"),
    ("SELECT percentile(n, array(0.5, 2.0)) FROM t", "percentile() takes a percentage from 0.0 to 1.0, and this call gives it 2.0,"),
    ("SELECT percentile(n, 0.5 + 1) FROM t", "percentile() takes a percentage from 0.0 to 1.0, and this call gives it 1.5,"),
    ("SELECT percentile(n, CAST(1.5 AS DOUBLE)) FROM t", "percentile() takes a percentage from 0.0 to 1.0, and this call gives it 1.5,"),
    ("SELECT percentile_approx(n, 1.5) FROM t", "percentile_approx() takes a percentage"),
    ("SELECT approx_percentile(n, -0.5, 100) FROM t", "approx_percentile() takes a percentage"),
    ("SELECT percentile_cont(1.5) WITHIN GROUP (ORDER BY n) FROM t", "percentile_cont() takes a percentage"),
    ("SELECT percentile_disc(-1) WITHIN GROUP (ORDER BY n) FROM t", "percentile_disc() takes a percentage"),
    ("SELECT percentile(n, NULL) FROM t", "percentile()'s percentage is NULL, so nothing ran."),
    ("SELECT percentile(n, n / 10) FROM t", "percentile()'s percentage reads a column (n / 10), so nothing ran."),
])
def test_a_percentage_spark_stops_on_stops_by_name(run, code, start):
    got = str(run(code))
    assert got.startswith(f"error: {start}") and "Spark stops on it too ([DATATYPE_MISMATCH." in got, got


@pytest.mark.parametrize("code, want", [
    ("SELECT percentile(n, 0) FROM t", [[1.0]]),
    ("SELECT percentile(n, 1) FROM t", [[4.0]]),
    ("SELECT percentile(n, array(0.0, 1.0)) FROM t", [["[1.0, 4.0]"]]),  # an array, shown as Spark shows it
    ("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY n) FROM t", [[2.0]]),
    ("SELECT median(n) FROM t", [[2.0]]),
])
def test_a_percentage_from_0_to_1_answers_as_before(run, code, want):
    assert run(code) == want


def test_the_dataframe_api_stops_the_same_way():
    from fabric_desktop.notebook import Kernel
    out = Kernel().run(
        "from pyspark.sql import functions as F\n"
        "df = spark.createDataFrame([(1,), (2,), (4,)], ['n'])\n"
        "for c in (F.percentile_approx('n', -0.1), F.percentile_approx('n', [0.5, 1.5])):\n"
        "    print('built')\n"
        "print('done')\n")
    assert out["status"] == "error" and "percentile_approx()'s percentage must be a number from 0.0 to 1.0" \
        in out["outputs"][-1]["evalue"], out
    out = Kernel().run(
        "from pyspark.sql import functions as F\n"
        "df = spark.createDataFrame([(1,), (2,), (4,)], ['n'])\n"
        "print(df.select(F.percentile_approx('n', 0.5), F.expr('percentile(n, 0.5)')).collect()[0][:])\n"
        "try:\n"
        "    df.select(F.expr('percentile(n, 1.5)')).collect()\n"
        "except ValueError as e:\n"
        "    print(str(e).split(',')[0])\n")
    text = "".join(o.get("text", "") for o in out["outputs"])
    assert text.splitlines() == ["(2, 2.0)", "percentile() takes a percentage from 0.0 to 1.0"], text
