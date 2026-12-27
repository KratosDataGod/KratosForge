"""Mutation batch 793: count_if and regr_count count 0 where no row counts (WR-923), also later in a COALESCE the
user wrote (docs/quality/mutation/batch-793.md). One first in the user's COALESCE is WR-930, tested with its fix."""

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
        assert result.status == "ok", output
        return output.get("rows")
    run("CREATE TABLE t (x INT); INSERT INTO t VALUES (1), (2)")
    yield run
    session.close()


@pytest.mark.parametrize("call, where", [("count_if(x > 5)", ""), ("count_if(x > 5)", " WHERE false"),
                                         ("regr_count(x, x)", " WHERE false")])
def test_a_count_after_the_first_argument_of_a_coalesce_still_counts_0(run, call, where):
    assert run(f"SELECT coalesce(NULL, {call}) FROM t{where}") == [[0]]

