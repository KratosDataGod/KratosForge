"""Mutation batch 882: platform_sql_service.py (the SQL page on a Databricks SQL or Snowflake warehouse,
WR-1091), first score. Each test kills a mutant that test_platform_sql left alive. See
docs/quality/mutation/batch-882.md. Every run goes to a stand-in engine adapter; nothing reaches a network."""

from __future__ import annotations

from typing import Any

import pyarrow as pa
import pytest

from fabric_desktop.engines import authorization as auth
from fabric_desktop.engines.contract import CellResult
from fabric_desktop.platform_sql_service import select_sql
from tests.test_platform_sql import DBX_CONN, Svc, wait
from tests.test_snowflake_screens_rpc import CONN as SF_CONN


class FakeSession:
    def __init__(self, result: CellResult, seen: list[Any]) -> None:
        self.result, self.seen = result, seen

    def execute(self, request: Any) -> CellResult:
        self.seen.append(request)
        return self.result

    def cancel(self) -> None:
        pass

    def close(self) -> None:
        pass


class FakeAdapter:
    def __init__(self, result: CellResult) -> None:
        self.result, self.seen = result, []

    def open_session(self, config: Any, authorization: Any) -> FakeSession:
        return FakeSession(self.result, self.seen)


def ok_result() -> CellResult:
    return CellResult("ok", table=pa.table({"v": [1]}))


def fake_svc(tmp_path: Any, conn: dict[str, Any], result: CellResult | None = None) -> tuple[Svc, FakeAdapter]:
    svc = Svc(tmp_path, conn)
    adapter = FakeAdapter(result or ok_result())
    svc._engine_adapter = lambda engine_id: adapter  # type: ignore[method-assign]
    return svc, adapter


def run(svc: Svc, conn_key: str = "profile:team:x", query: str = "SELECT 1", **kw: Any) -> dict[str, Any]:
    out = svc.platform_sql_start(conn_key, query, confirmed=True, **kw)
    return wait(svc, out["run"]["id"])


# --- select_sql ---------------------------------------------------------------------------------------

def test_select_refuses_a_platform_other_than_databricks_or_snowflake() -> None:
    for platform in ("duckdb", "tsql", "fabric", ""):
        with pytest.raises(ValueError, match="Pick a Databricks or Snowflake connection"):
            select_sql(platform, ["main", "sales", "orders"])


def test_select_takes_one_or_two_name_parts() -> None:
    assert select_sql("databricks", ["orders"]) == "SELECT * FROM `orders` LIMIT 100"
    assert select_sql("snowflake", ["RAW", "ORDERS"]) == 'SELECT * FROM "RAW"."ORDERS" LIMIT 100'


# --- what a run is handed, and what it reports --------------------------------------------------------

def test_a_platform_run_keeps_up_to_ten_thousand_rows(tmp_path: Any) -> None:
    svc, adapter = fake_svc(tmp_path, DBX_CONN)
    assert run(svc)["state"] == "completed"
    (request,) = adapter.seen
    assert request.result_rows == 10_000 and request.dialect == "databricks" and request.language == "sql"


def test_a_failed_statement_shows_the_warehouses_own_words(tmp_path: Any) -> None:
    result = CellResult("error", outputs=[{"type": "stream", "text": "working"},
                                          {"type": "error", "evalue": "TABLE_OR_VIEW_NOT_FOUND: main.sales.nope"}])
    svc, _ = fake_svc(tmp_path, DBX_CONN, result)
    status = run(svc)
    assert status["state"] == "failed" and status["error_kind"] == "platform"
    assert "TABLE_OR_VIEW_NOT_FOUND: main.sales.nope" in status["error"]


def test_a_failed_statement_without_words_says_the_warehouse_didnt_run_it(tmp_path: Any) -> None:
    svc, _ = fake_svc(tmp_path, DBX_CONN, CellResult("error"))
    status = run(svc)
    assert status["state"] == "failed" and status["error"] == "The warehouse didn't run the query."


def test_the_audit_line_names_the_databricks_connection_host_and_warehouse(tmp_path: Any) -> None:
    svc, _ = fake_svc(tmp_path, DBX_CONN)
    run(svc)
    params = svc.audits[-1][3]
    assert (params["connection"], params["warehouse"], params["account"], params["role"]) == (
        "adb-dev", "wh1", DBX_CONN["host"], "")


def test_a_connection_without_a_label_is_named_by_its_id(tmp_path: Any) -> None:
    conn = {k: v for k, v in DBX_CONN.items() if k != "label"}
    svc, _ = fake_svc(tmp_path, conn)
    run(svc)
    assert svc.audits[-1][3]["connection"] == "dev"


def test_the_audit_line_names_the_snowflake_account_role_and_warehouse(tmp_path: Any) -> None:
    svc, adapter = fake_svc(tmp_path, SF_CONN)
    status = run(svc)
    params = svc.audits[-1][3]
    assert (params["connection"], params["warehouse"], params["account"], params["role"]) == (
        "analytics", "DEV_WH", "myorg-myaccount", "ANALYST")
    assert status["platform"]["warehouse"] == "DEV_WH"
    assert adapter.seen[0].dialect == "snowflake"


def test_a_snowflake_connection_without_a_warehouse_says_where_to_pick_one(tmp_path: Any) -> None:
    svc, adapter = fake_svc(tmp_path, {k: v for k, v in SF_CONN.items() if k != "warehouse"})
    with pytest.raises(ValueError, match="This Snowflake connection has no warehouse"):
        svc.platform_sql_start("profile:team:analytics", "SELECT 1", confirmed=True)
    assert adapter.seen == [] and svc.sql_runs.recent() == []


@pytest.mark.parametrize("query", ["", "   \n", None])
def test_an_empty_query_is_refused_before_anything_else(tmp_path: Any, query: Any) -> None:
    svc, adapter = fake_svc(tmp_path, DBX_CONN)
    with pytest.raises(ValueError, match="The query is empty"):
        svc.platform_sql_start("profile:team:dev", query)
    assert adapter.seen == [] and svc.sql_runs.recent() == []


# --- who said yes -------------------------------------------------------------------------------------

def _record_by(monkeypatch: Any) -> list[str]:
    seen: list[str] = []
    real = auth.confirmed
    monkeypatch.setattr(auth, "confirmed", lambda engine, target, by: seen.append(by) or real(engine, target, by))
    return seen


def test_a_signed_in_person_is_named_as_the_one_who_said_yes(tmp_path: Any, monkeypatch: Any) -> None:
    seen = _record_by(monkeypatch)
    svc, _ = fake_svc(tmp_path, DBX_CONN)

    class Signer:
        def __init__(self, who: str | None) -> None:
            self.who = who

        def signed_in_user(self) -> str | None:
            return self.who
    svc._auth = Signer("ana@contoso.example")  # type: ignore[attr-defined]
    run(svc)
    run(svc, remembered=True)
    svc._auth = Signer(None)  # type: ignore[attr-defined]
    run(svc)
    assert seen == ["ana@contoso.example", "ana@contoso.example (remembered choice)", "this PC's user"]


def test_a_signer_that_cant_name_anyone_falls_back_to_this_pcs_user(tmp_path: Any, monkeypatch: Any) -> None:
    seen = _record_by(monkeypatch)
    svc, _ = fake_svc(tmp_path, DBX_CONN)
    svc._auth = object()  # type: ignore[attr-defined]
    assert run(svc)["state"] == "completed"
    assert seen == ["this PC's user"]


def test_a_preview_yes_is_not_a_remembered_one_unless_it_says_so(tmp_path: Any, monkeypatch: Any) -> None:
    seen = _record_by(monkeypatch)
    svc, adapter = fake_svc(tmp_path, DBX_CONN)
    out = svc.platform_sql_preview("profile:team:dev", ["main", "sales", "orders"], confirmed=True)
    wait(svc, out["run"]["id"])
    assert seen == ["this PC's user"]
    assert adapter.seen[0].code == "SELECT * FROM `main`.`sales`.`orders` LIMIT 100"
