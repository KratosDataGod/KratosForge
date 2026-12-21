"""Mutation batch 874 (docs/quality/mutation/batch-874.md): spark_builtins_sql.py on the lines #4067 (WR-1060)
changed, where an aggregate the engine writes as a CASE over several aggregates (skewness, kurtosis, corr) takes
the OVER or FILTER around it. Each test pins a Spark answer no earlier test checked:

- a scalar subquery inside skewness's argument is read as a value: its own aggregate is not one of the CASE's
  aggregates, so it doesn't take the FILTER or the window;
- a function that isn't an aggregate doesn't answer with OVER (...), as Spark refuses it."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

ROWS = "VALUES (1, 1.0D), (2, 1.0D), (3, 4.0D), (4, 2.0D) AS t(id, x)"
ZERO = "(SELECT max(y) FROM VALUES (0D) AS s(y))"


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture(scope="module", params=["spark", "databricks"])
def session(request):
    s = local_sql.DuckDBSession(SessionConfig("nb"))
    yield lambda code: s.execute(CellRequest(code, "sql", request.param))
    s.close()


def rows(session, code):
    result = session(code)
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output
    return [[float(v) if isinstance(v, str) and v not in ("None", "null") else v for v in row]
            for row in output.get("rows")]


def test_a_subquery_in_skewness_under_a_filter_is_a_value(session):
    # Spark 3.5.3: skewness of 1, 4, 2 (the rows with id > 1), plus 0
    got = rows(session, f"SELECT skewness(x + {ZERO}) FILTER (WHERE id > 1) FROM {ROWS}")
    assert got == [[pytest.approx(0.38180177416060485)]]


def test_a_subquery_in_skewness_over_a_window_is_a_value(session):
    got = rows(session, f"SELECT id, skewness(x + {ZERO}) OVER (ORDER BY id) FROM {ROWS} ORDER BY id")
    assert got == [[1, None], [2, None], [3, pytest.approx(0.7071067811865476)], [4, pytest.approx(0.816496580927726)]]


@pytest.mark.parametrize("call", ["cot(x)", "nanvl(x, 0D)"])
def test_a_function_that_isnt_an_aggregate_takes_no_window(session, call):
    # Spark stops: cot and nanvl aren't aggregate or window functions. The engine writes each as other SQL, and that
    # SQL must not run with OVER (...) moved onto nothing
    result = session(f"SELECT id, {call} OVER (PARTITION BY 1) FROM {ROWS} ORDER BY id")
    assert result.status != "ok"


@pytest.mark.parametrize("code, want", [
    (f"SELECT id, skewness(x) OVER () FROM {ROWS} ORDER BY id",
     [[i, pytest.approx(0.816496580927726)] for i in range(1, 5)]),
    # a named window with a frame added: the frame is kept, so each pair of rows is its own frame
    ((f"SELECT id, skewness(x) OVER (w ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) FROM {ROWS} WINDOW w AS "
      "(ORDER BY id) ORDER BY id"), [[1, None], [2, None], [3, 0.0], [4, 0.0]]),
    (f"SELECT id, kurtosis(x) OVER (w ORDER BY id) FROM {ROWS} WINDOW w AS (PARTITION BY 1) ORDER BY id",
     [[1, None], [2, None], [3, pytest.approx(-1.5)], [4, pytest.approx(-1.0)]]),
])
def test_an_empty_window_and_a_named_one_with_more_added(session, code, want):
    assert rows(session, code) == want
