"""WR-367: size() and cardinality() of a MAP column, and explode / LATERAL VIEW of one, stopped with DuckDB's binder
error (ARRAY_LENGTH or UNNEST of a MAP) in a Spark or Databricks SQL cell, though the notebook's spark.sql answered
them: the cell's session wrote the typed fixes for text and reverse only. It now writes spark_complex's size,
explode and lateral fixes too. size of NULL is -1, as the arrays' size already is on this PC."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = ("CREATE TABLE t (id INT, m MAP<STRING, INT>, a ARRAY<INT>); INSERT INTO t VALUES "
         "(1, map('a', 1, 'b', 2), array(1, 2)), (2, map(), array()), (3, NULL, NULL)")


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
    ("SELECT id, size(m), cardinality(m), size(a) FROM t ORDER BY id", [[1, 2, 2, 2], [2, 0, 0, 0], [3, -1, -1, -1]]),
    ("SELECT size(map_filter(m, (k, v) -> v > 1)) FROM t ORDER BY id", [[1], [0], [-1]]),
    ("WITH w AS (SELECT * FROM t) SELECT id, size(m) FROM w ORDER BY id", [[1, 2], [2, 0], [3, -1]]),
    ("SELECT id, explode(m) FROM t ORDER BY id, key", [[1, "a", 1], [1, "b", 2]]),
    ("SELECT id, k, v FROM t LATERAL VIEW explode(m) x AS k, v ORDER BY id, k", [[1, "a", 1], [1, "b", 2]]),
    ("SELECT id, k FROM t LATERAL VIEW OUTER explode(m) x AS k, v ORDER BY id, k",
     [[1, "a"], [1, "b"], [2, None], [3, None]]),  # OUTER keeps an empty or NULL map's row
    ("SELECT explode(a) FROM t ORDER BY 1", [[1], [2]]),  # arrays as before
    ("SELECT size(map('x', 1)), size(array(1, 2, 3))", [[1, 3]]),
])
def test_a_map_columns_size_and_explode(run, code, want):
    if run.dialect == "databricks":  # size of NULL is NULL with ANSI on (WR-372), -1 with it off
        want = [[None if v == -1 else v for v in row] for row in want]
    assert run(code) == want
