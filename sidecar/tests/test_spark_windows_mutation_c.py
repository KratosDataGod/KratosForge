"""Mutation tests for spark_windows' WR-376 frame order (docs/quality/mutation/batch-830.md): only a bound of 0
on the wrong side (0 FOLLOWING first, 0 PRECEDING last) is moved to the other side, so 0 FOLLOWING AND CURRENT ROW
and CURRENT ROW AND 0 PRECEDING, which DuckDB refuses as written, read as the current row.
Answers are Spark 3.5.5's for the same queries."""

from __future__ import annotations

import pytest
import sqlglot
from sqlglot import exp

from fabric_desktop import spark_windows
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = "CREATE TABLE w (i INT, v INT); INSERT INTO w VALUES (1, 10), (2, 20), (3, 30)"


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    assert not str(run(TABLE)).startswith("error")
    yield run
    session.close()


def _spec(frame: str) -> exp.WindowSpec:
    window = sqlglot.parse_one(f"SELECT sum(v) OVER (ORDER BY i {frame}) FROM w", read="spark").find(exp.Window)
    assert window is not None
    spark_windows._check_frame_order(window)
    spec = window.args["spec"]
    assert isinstance(spec, exp.WindowSpec)
    return spec


def _sides(spec: exp.WindowSpec) -> tuple[str, str]:
    return str(spec.args.get("start_side") or "").upper(), str(spec.args.get("end_side") or "").upper()


def test_0_following_and_current_row_is_the_current_row(run):
    """DuckDB refuses a frame from a following row to the current row, as written."""
    assert _sides(_spec("ROWS BETWEEN 0 FOLLOWING AND CURRENT ROW"))[0] == "PRECEDING"
    assert run("SELECT i, sum(v) OVER (ORDER BY i ROWS BETWEEN 0 FOLLOWING AND CURRENT ROW) FROM w ORDER BY i") == \
        [[1, "10"], [2, "20"], [3, "30"]]


def test_current_row_and_0_preceding_is_the_current_row(run):
    """DuckDB refuses a frame from the current row to a preceding row, as written."""
    assert str(_spec("ROWS BETWEEN CURRENT ROW AND 0 PRECEDING").args.get("end_side")).upper() == "FOLLOWING"
    assert run("SELECT i, sum(v) OVER (ORDER BY i ROWS BETWEEN CURRENT ROW AND 0 PRECEDING) FROM w ORDER BY i") == \
        [[1, "10"], [2, "20"], [3, "30"]]
