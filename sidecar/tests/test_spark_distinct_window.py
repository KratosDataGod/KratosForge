"""WR-368: Spark stops on any aggregate with DISTINCT used as a window function ([DISTINCT_WINDOW_FUNCTION_UNSUPPORTED],
checked against Apache Spark 3.5.5), count(DISTINCT n) OVER () and the like, in SQL and in the DataFrame API.
DuckDB answered them, so a query that runs on this PC would stop in Fabric. They now stop by name here too."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from fabric_desktop.spark_windows import DISTINCT_WINDOW

REFUSED = DISTINCT_WINDOW.split("{call}")[1][:40]


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run("CREATE TABLE t (n INT); INSERT INTO t VALUES (1), (1), (4)")).startswith("error")
    yield run
    session.close()


@pytest.mark.parametrize("code, call", [
    ("SELECT count(DISTINCT n) OVER () FROM t", "count()"),
    ("SELECT sum(DISTINCT n) OVER (PARTITION BY n) FROM t", "sum()"),
    ("SELECT avg(DISTINCT n) OVER (ORDER BY n ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) FROM t", "avg()"),
    ("SELECT median(DISTINCT n) OVER () FROM t", "median()"),
    ("SELECT percentile(DISTINCT n, 0.5) OVER () FROM t", "percentile()"),
    ("SELECT first(DISTINCT n) OVER () FROM t", "first()"),
    ("SELECT n FROM t WHERE n IN (SELECT count(DISTINCT n) OVER () FROM t)", "count()"),  # in a subquery too
    ("SELECT count(DISTINCT n) FILTER (WHERE n > 0) OVER () FROM t", "count()"),  # through FILTER (Second)
    ("SELECT sum(DISTINCT n) FILTER (WHERE n > 0) OVER (PARTITION BY n) FROM t", "sum()"),
])
def test_distinct_inside_a_window_stops_by_name(run, code, call):
    got = str(run(code))
    assert got.startswith(f"error: {call} ") and REFUSED in got, got


@pytest.mark.parametrize("code, want", [
    ("SELECT count(DISTINCT n) FROM t", [[2]]),  # not a window
    ("SELECT size(collect_set(n) OVER ()) FROM t", [[2], [2], [2]]),  # what the message suggests
    ("SELECT approx_count_distinct(n) OVER () FROM t", [[2], [2], [2]]),
    ("SELECT n, count(n) OVER (PARTITION BY n) FROM t ORDER BY n", [[1, 2], [1, 2], [4, 1]]),
    ("SELECT (SELECT count(DISTINCT n) FROM t), sum(n) OVER () FROM t", [[2, 6]] * 3),
])
def test_other_windows_and_distinct_aggregates_run_as_before(run, code, want):
    got = run(code)
    assert [[int(v) for v in row] for row in got] == want, got


def test_the_dataframe_api_stops_the_same_way():
    from fabric_desktop.notebook import Kernel
    out = Kernel().run(
        "from pyspark.sql import functions as F, Window\n"
        "df = spark.createDataFrame([(1,), (1,), (4,)], ['n'])\n"
        "for c in (F.countDistinct('n'), F.sum_distinct('n'), F.count('n')):\n"
        "    try:\n"
        "        print(df.select(c.over(Window.partitionBy())).collect()[0][0])\n"
        "    except ValueError as e:\n"
        "        print(str(e).split(',')[0])\n")
    text = "".join(o.get("text", "") for o in out["outputs"])
    assert text.splitlines() == ["count() can't take DISTINCT inside a window (OVER)",
                                 "sum() can't take DISTINCT inside a window (OVER)", "3"], text
