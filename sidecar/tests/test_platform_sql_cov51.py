"""WR-1091 lines (#4054) no test reached: start_platform without a runner, a Stop that lands while the warehouse
runs the query, a cancel the warehouse refuses, a statement the warehouse fails, a preview on another platform, a
Snowflake connection with no warehouse, and an empty query on the SQL page. Against the same fakes as
test_platform_sql.py; nothing leaves this PC."""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any

import pyarrow as pa
import pytest

from fabric_desktop import sql_exec
from fabric_desktop.platform_sql_service import select_sql
from tests.test_databricks_sql import FakeWorkspace
from tests.test_platform_sql import DBX_CONN, Svc, limits, posts, wait
from tests.test_snowflake_screens_rpc import CONN as SF_CONN


def _runs(tmp_path: Any) -> sql_exec.SqlExecutions:
    return sql_exec.SqlExecutions(tmp_path, token=lambda: "", limits=limits(), command=["false"])


def test_start_platform_without_a_runner_says_so(tmp_path: Any) -> None:
    runs = _runs(tmp_path)
    with pytest.raises(ValueError, match="^Platform queries aren't available here.$"):
        runs.start_platform("SELECT 1", "databricks", {}, None)  # type: ignore[arg-type]
    assert runs._runs == {}


def test_a_stop_while_the_warehouse_runs_drops_its_rows(tmp_path: Any) -> None:
    runs = _runs(tmp_path)

    def stopped_while_running(run: Any) -> pa.Table:
        runs.cancel(run.id)  # Stop pressed while the warehouse worked; its answer then arrives
        return pa.table({"v": [1, 2]})

    status = runs.start_platform("SELECT 1", "snowflake", {"engine": "snowflake-sql"}, stopped_while_running)
    for _ in range(400):
        status = runs.status(status["id"])
        if status["state"] not in ("queued", "running", "cancelling"):
            break
        time.sleep(0.01)
    assert status["state"] == "cancelled"
    assert status["rows"] == 0 and status["error"] == "Stopped." and status["columns"] == []


def test_a_cancel_the_warehouse_refuses_is_reported_by_type_only(capsys: Any) -> None:
    class Refuses:
        def cancel(self) -> None:
            raise RuntimeError("token=dapiSECRET123 can't cancel s1")

    sql_exec.SqlExecutions._cancel_platform(SimpleNamespace(session=Refuses()))
    err = capsys.readouterr().err
    assert err == "sql: couldn't cancel on the warehouse: RuntimeError\n"
    sql_exec.SqlExecutions._cancel_platform(SimpleNamespace(session=None))  # not open yet: nothing to cancel
    assert capsys.readouterr().err == ""


def test_a_statement_the_warehouse_fails_fails_the_run_with_its_message(tmp_path: Any) -> None:
    ws = FakeWorkspace(fail="[TABLE_OR_VIEW_NOT_FOUND] The table `main`.`sales`.`gone` cannot be found.")
    svc = Svc(tmp_path, DBX_CONN, ws=ws)
    out = svc.platform_sql_start("profile:team:dev", "SELECT * FROM main.sales.gone", confirmed=True)
    status = wait(svc, out["run"]["id"])
    assert status["state"] == "failed" and status["error_kind"] == "platform"
    assert "TABLE_OR_VIEW_NOT_FOUND" in status["error"]
    assert posts(ws) == ["SELECT * FROM main.sales.gone"]


def test_a_preview_on_another_platform_is_refused() -> None:
    with pytest.raises(ValueError, match="^Pick a Databricks or Snowflake connection.$"):
        select_sql("fabric", ["lh", "dbo", "t"])


def test_a_snowflake_connection_without_a_warehouse_says_where_to_pick_one(tmp_path: Any) -> None:
    svc = Svc(tmp_path, {**SF_CONN, "warehouse": ""})
    with pytest.raises(ValueError, match="^This Snowflake connection has no warehouse. Pick one for it in Settings > Connections.$"):
        svc.platform_sql_start("profile:team:sf", "SELECT 1")
    assert svc.audits == []


@pytest.mark.parametrize("query", ["", "   ", None])
def test_an_empty_query_runs_nothing(tmp_path: Any, query: Any) -> None:
    ws = FakeWorkspace()
    svc = Svc(tmp_path, DBX_CONN, ws=ws)
    with pytest.raises(ValueError, match="^The query is empty.$"):
        svc.platform_sql_start("profile:team:dev", query, confirmed=True)
    assert ws.calls == [] and svc.audits == []


def test_a_statement_with_no_rows_completes_with_an_empty_result(tmp_path: Any) -> None:
    runs = _runs(tmp_path)
    status = runs.start_platform("USE WAREHOUSE w", "snowflake", {"engine": "snowflake-sql"}, lambda run: None)
    for _ in range(400):
        status = runs.status(status["id"])
        if status["state"] not in ("queued", "running", "cancelling"):
            break
        time.sleep(0.01)
    assert status["state"] == "completed" and status["error"] == ""
    assert status["rows"] == 0 and status["columns"] == []
