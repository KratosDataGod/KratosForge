"""HAVING over aggregates this PC rewrites (a decimal's avg, count_if, Databricks' division), as Spark 3.5.3
answers it (WR-1306).

Those rewrites read a struct's fields inside their own lambdas (r.a). In a HAVING, DuckDB binds r.a as a table's
column, so each query stopped with "column a must appear in the GROUP BY clause"; HAVING r, naming such an
aggregate in the select list, did too. Spark answers them."""

from __future__ import annotations

from decimal import Decimal

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from fabric_desktop.notebook import Kernel

T = (
    "WITH t AS (SELECT * FROM VALUES ('x', 1, CAST(1.50 AS DECIMAL(10,2))), ('x', 2, CAST(2.25 AS DECIMAL(10,2))), "
    "('y', 3, NULL) AS t(g, a, d)) "
)
X = Decimal("1.875000")


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("SELECT g, avg(d) AS r FROM t GROUP BY g HAVING avg(d) > 0", [("x", X)]),
        (
            "SELECT g, count(*) AS r FROM t GROUP BY g HAVING count_if(a > 1) > 0 ORDER BY g",
            [("x", 2), ("y", 1)],
        ),
        ("SELECT g, avg(d) AS r FROM t GROUP BY g HAVING r IS NOT NULL", [("x", X)]),
        ("SELECT g FROM t GROUP BY g HAVING sum(d) / count(*) > 1", [("x",)]),
        (
            (
                "SELECT g, count_if(a > 1) AS c, avg(d) AS v FROM t GROUP BY g "
                "HAVING count(*) >= 1 AND (avg(d) > 1 OR avg(d) IS NULL) ORDER BY g"
            ),
            [("x", 1, X), ("y", 1, None)],
        ),
    ],
)
def test_having_over_rewritten_aggregates_answers_as_spark(spark, query, expected):
    assert [tuple(r) for r in spark.sql(T + query).collect()] == expected


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_having_over_rewritten_aggregates_runs_in_a_sql_cell(dialect):
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    for query, rows in (
        ("SELECT g, avg(d) AS r FROM t GROUP BY g HAVING r IS NOT NULL", 1),
        ("SELECT g, count(*) AS r FROM t GROUP BY g HAVING count_if(a > 1) > 0", 2),
        (
            "SELECT g, sum(a) / count(*) AS r FROM t GROUP BY g HAVING sum(a) / count(*) > 2",
            1,
        ),
        ("SELECT g, sum(a) / count(*) AS r FROM t GROUP BY g HAVING r > 2", 1),
    ):
        result = session.execute(CellRequest(T + query, "sql", dialect))
        assert result.status == "ok", (dialect, query, result.outputs)
        assert len(result.outputs[-1]["rows"]) == rows, (dialect, query)
