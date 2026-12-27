"""WR-1091: the SQL page on a Databricks SQL warehouse or a Snowflake warehouse, against fakes. Nothing
runs until the person confirms (or the profile's policy allows the engine), only reads are ever sent,
the result lands in the run's snapshot so paging works as for any run, Stop cancels on the warehouse,
and the audit line never holds the SQL."""

from __future__ import annotations

import time
from typing import Any

import pytest

from fabric_desktop import app_settings, sql_exec
from fabric_desktop import engines_service as es
from fabric_desktop.engines import databricks_sql as dbsql
from fabric_desktop.engines import snowflake_auth as sa
from fabric_desktop.engines import snowflake_remote as sr
from fabric_desktop.engines import snowflake_warehouse as sw
from fabric_desktop.platform_sql_service import PlatformSqlMixin, select_sql
from tests.test_databricks_sql import FakeWorkspace, tokens
from tests.test_snowflake_objects import TOKEN, FakeSnowflake, answer
from tests.test_snowflake_screens_rpc import CONN as SF_CONN
from tests.test_snowflake_screens_rpc import WAREHOUSE

DBX_CONN = {"platform": "databricks", "id": "dev", "label": "adb-dev", "host": "https://adb-1234567890123456.7.azuredatabricks.net",
            "credential": {"method": "oauth-u2m"}, "catalog": "main", "schema": "sales", "compute": {"warehouse_id": "wh1"}}


def limits(minutes: float = 10) -> Any:
    return lambda: {**{k: app_settings.DEFAULTS[k] for k in app_settings.SQL_RANGES}, "sql_temp_dir": "",
                    "sql_time_limit_minutes": minutes, "sql_time_limit_by_policy": False}


class Svc(es.EnginesMixin, PlatformSqlMixin):
    def __init__(self, tmp_path: Any, conn: dict[str, Any], policy: dict[str, Any] | None = None,
                 ws: FakeWorkspace | None = None, sf: FakeSnowflake | None = None, minutes: float = 10) -> None:
        self.conn, self.policy = conn, policy or {}
        self.ws, self.sf = ws or FakeWorkspace(), sf
        self.audits: list[tuple[Any, ...]] = []
        self.sql_runs = sql_exec.SqlExecutions(tmp_path / "data", token=lambda: "STORAGE", audit=lambda *a, **k: self.audits.append(a),
                                               limits=limits(minutes), command=["false"])

    def _connection(self, key: str) -> tuple[dict[str, Any], dict[str, Any], str]:
        return self.conn, self.policy, "Team"

    def _dbx_client(self) -> dbsql.Client:
        return dbsql.Client(tokens(), self.ws, sleep=lambda s: None)

    def _discovery_client(self, connection: dict[str, Any]) -> Any:
        return self._dbx_client()

    def _snowflake_client(self, connection: dict[str, Any]) -> Any:
        return sr.Client(sa.TokenProvider("myorg-myaccount", "pat", lambda: (TOKEN, None)), http=self.sf, sleep=lambda s: None)

    def _engine_adapter(self, engine_id: str) -> Any:
        if engine_id == "databricks-sql":
            return dbsql.DatabricksSqlAdapter(client_for=lambda conn: self._dbx_client(), sleep=lambda s: None)
        return sw.SnowflakeSqlAdapter(client_for=lambda conn: self._snowflake_client(conn))


def wait(svc: Svc, run_id: str) -> dict[str, Any]:
    for _ in range(400):
        status = svc.sql_runs.status(run_id)
        if status["state"] not in ("queued", "running", "cancelling"):
            return status
        time.sleep(0.01)
    raise AssertionError("the run never finished")


def posts(ws: FakeWorkspace) -> list[str]:
    return [c[3]["statement"] for c in ws.calls if c[0] == "POST" and c[1] == "/api/2.0/sql/statements"]


# --- select_sql: names quoted for the platform --------------------------------------------------------

def test_a_select_quotes_each_name_for_its_platform() -> None:
    assert select_sql("databricks", ["main", "sales", "orders"]) == "SELECT * FROM `main`.`sales`.`orders` LIMIT 100"
    assert select_sql("snowflake", ["ANALYTICS", "SALES", "ORDERS"]) == 'SELECT * FROM "ANALYTICS"."SALES"."ORDERS" LIMIT 100'
    assert select_sql("databricks", ["main", "sales", "we`ird"]).endswith("`we``ird` LIMIT 100")
    assert select_sql("snowflake", ["DB", "S", 'a"b']).endswith('"a""b" LIMIT 100')


@pytest.mark.parametrize("parts", [[], ["a", "b", "c", "d"], ["a\nb"], [""], "main.sales.orders", [1]])
def test_a_select_refuses_names_it_cant_quote(parts: Any) -> None:
    with pytest.raises(ValueError):
        select_sql("databricks", parts)


def test_select_runs_nothing(tmp_path: Any) -> None:
    svc = Svc(tmp_path, DBX_CONN)
    out = svc.platform_sql_select("profile:team:dev", ["main", "sales", "orders"])
    assert out == {"sql": "SELECT * FROM `main`.`sales`.`orders` LIMIT 100;", "dialect": "databricks"}
    assert svc.ws.calls == []


# --- Databricks ---------------------------------------------------------------------------------------

def test_databricks_asks_first_naming_the_warehouse_and_sends_nothing(tmp_path: Any) -> None:
    svc = Svc(tmp_path, DBX_CONN)
    out = svc.platform_sql_start("profile:team:dev", "SELECT 1")
    assert out["needs_confirm"] and out["warehouse"]["name"] == "Shared" and out["warehouse"]["state"] == "stopped"
    assert out["platform"] == "databricks" and out["host"].startswith("https://adb-")
    assert posts(svc.ws) == []
    assert svc.sql_runs.recent() == []


def test_the_remember_policy_takes_away_dont_ask_again(tmp_path: Any, monkeypatch: Any) -> None:
    from fabric_desktop import app_settings
    svc = Svc(tmp_path, DBX_CONN)
    assert svc.platform_sql_start("profile:team:dev", "SELECT 1")["remember"] is True
    real = app_settings.value
    monkeypatch.setattr(app_settings, "value", lambda key: False if key == "sql_platform_remember" else real(key))
    out = svc.platform_sql_start("profile:team:dev", "SELECT 1", confirmed=True, remembered=True)
    assert out["needs_confirm"] and out["remember"] is False, "a remembered yes isn't taken under the policy"
    assert posts(svc.ws) == [] and svc.sql_runs.recent() == []
    assert svc.platform_sql_start("profile:team:dev", "SELECT 1", confirmed=True)["ok"], "a yes from the dialog still runs"


def test_databricks_runs_after_the_confirm_and_pages_like_any_run(tmp_path: Any) -> None:
    svc = Svc(tmp_path, DBX_CONN)
    out = svc.platform_sql_start("profile:team:dev", "SELECT id, name FROM main.sales.orders", confirmed=True)
    assert out["ok"] and out["run"]["target"] == "platform" and out["run"]["platform"]["warehouse"] == "wh1"
    status = wait(svc, out["run"]["id"])
    assert status["state"] == "completed" and status["rows"] == 2 and [c["name"] for c in status["columns"]] == ["id", "name"]
    page = svc.sql_runs.page(status["id"])
    assert page["rows"] == [[1, "a"], [2, None]]
    assert posts(svc.ws) == ["SELECT id, name FROM main.sales.orders"]


def test_a_databricks_write_is_refused_before_anything_is_sent(tmp_path: Any) -> None:
    svc = Svc(tmp_path, DBX_CONN)
    out = svc.platform_sql_start("profile:team:dev", "SELECT 1; DROP TABLE main.sales.orders", confirmed=True)
    status = wait(svc, out["run"]["id"])
    assert status["state"] == "failed" and status["error_kind"] == "permission" and "DROP" in status["error"]
    assert posts(svc.ws) == []


def test_a_never_policy_refuses_and_a_policy_that_allows_runs_without_asking(tmp_path: Any) -> None:
    never = Svc(tmp_path, DBX_CONN, policy={"remote_compute": "never"})
    out = never.platform_sql_start("profile:team:dev", "SELECT 1", confirmed=True)
    assert out["refused"] and not out["ok"] and never.ws.calls == []
    allowed = Svc(tmp_path, DBX_CONN, policy={"remote_compute": "policy", "allowed_remote_engines": ["databricks-sql"]})
    out = allowed.platform_sql_start("profile:team:dev", "SELECT 1")
    assert out.get("ok") and wait(allowed, out["run"]["id"])["state"] == "completed"


def test_the_preview_reads_the_named_table_quoted(tmp_path: Any) -> None:
    svc = Svc(tmp_path, DBX_CONN)
    assert svc.platform_sql_preview("profile:team:dev", ["main", "sales", "orders"])["needs_confirm"]
    out = svc.platform_sql_preview("profile:team:dev", ["main", "sales", "orders"], confirmed=True)
    wait(svc, out["run"]["id"])
    assert posts(svc.ws) == ["SELECT * FROM `main`.`sales`.`orders` LIMIT 100"]


def test_stop_cancels_the_statement_on_the_warehouse(tmp_path: Any) -> None:
    ws = FakeWorkspace(polls=10_000)
    ws.on_poll = lambda: time.sleep(0.005)
    svc = Svc(tmp_path, DBX_CONN, ws=ws)
    out = svc.platform_sql_start("profile:team:dev", "SELECT 1", confirmed=True)
    for _ in range(400):
        if ws.n:
            break
        time.sleep(0.01)
    svc.sql_runs.cancel(out["run"]["id"])
    status = wait(svc, out["run"]["id"])
    assert status["state"] == "cancelled" and ws.cancelled == ["s1"]


def test_the_audit_line_names_where_it_ran_never_the_sql(tmp_path: Any) -> None:
    svc = Svc(tmp_path, DBX_CONN)
    out = svc.platform_sql_start("profile:team:dev", "SELECT 'secret-value' AS v", confirmed=True)
    wait(svc, out["run"]["id"])
    action, outcome, _seconds, params = svc.audits[-1][:4]
    assert action == "sql_execution" and outcome == "ok"
    assert params["target"] == "platform" and params["engine"] == "databricks-sql" and params["warehouse"] == "wh1"
    assert "secret-value" not in repr(svc.audits)


def test_a_connection_without_a_warehouse_says_where_to_pick_one(tmp_path: Any) -> None:
    svc = Svc(tmp_path, {**DBX_CONN, "compute": {}})
    with pytest.raises(ValueError, match="Settings > Connections"):
        svc.platform_sql_start("profile:team:dev", "SELECT 1")


def test_only_databricks_and_snowflake_connections_run_here(tmp_path: Any) -> None:
    svc = Svc(tmp_path, {"platform": "fabric", "id": "x"})
    with pytest.raises(ValueError, match="Databricks SQL warehouses and Snowflake"):
        svc.platform_sql_start("profile:team:x", "SELECT 1")


# --- Snowflake ----------------------------------------------------------------------------------------

def sf_fake() -> FakeSnowflake:
    return FakeSnowflake({"SHOW WAREHOUSES": WAREHOUSE,
                          "SELECT": answer(["REGION", "REVENUE"], [["West", "12.5"], ["East", "3"]])})


def test_snowflake_asks_with_the_warehouse_state_then_runs(tmp_path: Any) -> None:
    fake = sf_fake()
    svc = Svc(tmp_path, SF_CONN, sf=fake)
    ask = svc.platform_sql_start("profile:team:analytics", "SELECT REGION, REVENUE FROM SALES.RAW.ORDERS")
    assert ask["needs_confirm"] and ask["warehouse"]["state"] == "suspended" and ask["role"] == "ANALYST"
    assert ask["account"] == "myorg-myaccount"
    assert all(not c["body"].get("warehouse") for c in fake.calls if c["method"] == "POST")
    out = svc.platform_sql_start("profile:team:analytics", "SELECT REGION, REVENUE FROM SALES.RAW.ORDERS", confirmed=True)
    status = wait(svc, out["run"]["id"])
    assert status["state"] == "completed" and status["rows"] == 2
    assert svc.sql_runs.page(status["id"])["rows"][0][0] == "West"


def test_a_snowflake_write_is_refused_before_anything_is_sent(tmp_path: Any) -> None:
    fake = sf_fake()
    svc = Svc(tmp_path, SF_CONN, sf=fake)
    out = svc.platform_sql_start("profile:team:analytics", "CREATE TABLE T AS SELECT 1", confirmed=True)
    status = wait(svc, out["run"]["id"])
    assert status["state"] == "failed" and status["error_kind"] == "permission"
    assert not any(c["method"] == "POST" for c in fake.calls)


def test_the_token_never_reaches_the_answer(tmp_path: Any) -> None:
    svc = Svc(tmp_path, SF_CONN, sf=sf_fake())
    out = svc.platform_sql_start("profile:team:analytics", "SELECT 1", confirmed=True)
    status = wait(svc, out["run"]["id"])
    assert TOKEN not in repr(out) and TOKEN not in repr(status)


# --- sql_exec.start_platform --------------------------------------------------------------------------

def test_start_platform_refuses_other_dialects_and_empty_queries(tmp_path: Any) -> None:
    runs = sql_exec.SqlExecutions(tmp_path, token=lambda: "", limits=limits(), command=["false"])
    with pytest.raises(ValueError, match="databricks or snowflake"):
        runs.start_platform("SELECT 1", "spark", {}, lambda run: None)
    with pytest.raises(ValueError, match="empty"):
        runs.start_platform("  ", "snowflake", {}, lambda run: None)


def test_a_runner_error_fails_the_run_without_a_token(tmp_path: Any) -> None:
    runs = sql_exec.SqlExecutions(tmp_path, token=lambda: "", limits=limits(), command=["false"])

    def boom(run: Any) -> Any:
        raise RuntimeError("Bearer " + TOKEN + " was refused")

    status = runs.start_platform("SELECT 1", "snowflake", {"engine": "snowflake-sql"}, boom)
    for _ in range(200):
        status = runs.status(status["id"])
        if status["state"] == "failed":
            break
        time.sleep(0.01)
    assert status["state"] == "failed" and status["error_kind"] == "platform" and TOKEN not in status["error"]


def test_the_time_limit_cancels_on_the_warehouse(tmp_path: Any) -> None:
    ws = FakeWorkspace(polls=10_000)
    ws.on_poll = lambda: time.sleep(0.005)
    svc = Svc(tmp_path, DBX_CONN, ws=ws, minutes=0.002)  # about 0.12 s
    out = svc.platform_sql_start("profile:team:dev", "SELECT 1", confirmed=True)
    status = wait(svc, out["run"]["id"])
    assert status["state"] == "timed_out" and ws.cancelled == ["s1"]


def test_a_time_limit_that_fires_after_the_run_ended_changes_nothing(tmp_path: Any) -> None:
    svc = Svc(tmp_path, DBX_CONN)
    out = svc.platform_sql_start("profile:team:dev", "SELECT 1", confirmed=True)
    status = wait(svc, out["run"]["id"])
    run = svc.sql_runs._runs[out["run"]["id"]]
    assert status["state"] == "completed" and run.timer is not None and run.timer.finished.is_set(), "the timer is cancelled"
    svc.sql_runs._platform_time_up(run)  # a late timer
    assert svc.sql_runs.status(run.id)["state"] == "completed" and svc.ws.cancelled == []


def test_a_stop_while_the_session_opens_sends_nothing(tmp_path: Any) -> None:
    svc = Svc(tmp_path, DBX_CONN)
    adapter = svc._engine_adapter("databricks-sql")
    opened = adapter.open_session

    def open_then_stop(*a: Any, **k: Any) -> Any:
        session = opened(*a, **k)
        for run in list(svc.sql_runs._runs.values()):
            svc.sql_runs.cancel(run.id)
        return session
    adapter.open_session = open_then_stop
    svc._engine_adapter = lambda engine_id: adapter  # type: ignore[method-assign]
    out = svc.platform_sql_start("profile:team:dev", "SELECT 1", confirmed=True)
    assert wait(svc, out["run"]["id"])["state"] == "cancelled"
    assert posts(svc.ws) == [], "no statement reached the warehouse"


def test_a_stop_just_before_execute_still_cancels_on_the_warehouse(tmp_path: Any) -> None:
    """WR-1092: a Stop that lands after the opening check but before the cell starts reaches a session with
    nothing running, which ignores it; it's sent again once the statement runs, so it doesn't run on."""
    ws = FakeWorkspace(polls=10_000)
    ws.on_poll = lambda: time.sleep(0.005)
    svc = Svc(tmp_path, DBX_CONN, ws=ws)
    adapter = svc._engine_adapter("databricks-sql")
    opened = adapter.open_session
    ignored: list[bool] = []

    def open_session(*a: Any, **k: Any) -> Any:
        session = opened(*a, **k)
        execute = session.execute

        def stop_then_execute(*ea: Any, **ek: Any) -> Any:
            for run in list(svc.sql_runs._runs.values()):
                svc.sql_runs.cancel(run.id)
                ignored.append(run.cancel_sent)
            return execute(*ea, **ek)
        session.execute = stop_then_execute
        return session
    adapter.open_session = open_session
    svc._engine_adapter = lambda engine_id: adapter  # type: ignore[method-assign]
    out = svc.platform_sql_start("profile:team:dev", "SELECT 1", confirmed=True)
    status = wait(svc, out["run"]["id"])
    assert ignored == [False], "the first Stop found no cell running"
    assert status["state"] == "cancelled" and ws.cancelled == ["s1"], "the statement was cancelled on the warehouse"
    assert ws.n < 100, "it didn't poll on to the end"


def test_a_stop_while_running_is_sent_once(tmp_path: Any) -> None:
    ws = FakeWorkspace(polls=10_000)
    ws.on_poll = lambda: time.sleep(0.005)
    svc = Svc(tmp_path, DBX_CONN, ws=ws)
    out = svc.platform_sql_start("profile:team:dev", "SELECT 1", confirmed=True)
    for _ in range(400):
        if ws.n:
            break
        time.sleep(0.01)
    svc.sql_runs.cancel(out["run"]["id"])
    time.sleep(0.3)  # the watcher looks a few times
    assert wait(svc, out["run"]["id"])["state"] == "cancelled" and ws.cancelled == ["s1"]


def test_a_warehouse_state_that_cant_be_read_still_asks(tmp_path: Any) -> None:
    svc = Svc(tmp_path, DBX_CONN)

    class Broken:
        def warehouse(self, warehouse_id: str) -> Any:
            raise dbsql.DatabricksError("The workspace refused it (403). token=dapiSECRET123")
    svc._discovery_client = lambda conn: Broken()  # type: ignore[method-assign]
    out = svc.platform_sql_start("profile:team:dev", "SELECT 1")
    assert out["needs_confirm"] and out["warehouse"]["id"] == "wh1" and "403" in out["warehouse"]["error"]
    assert "dapiSECRET123" not in str(out)


def test_a_remembered_yes_is_marked_as_one(tmp_path: Any, monkeypatch: Any) -> None:
    from fabric_desktop.engines import authorization as auth
    seen: list[str] = []
    real = auth.confirmed
    monkeypatch.setattr(auth, "confirmed", lambda engine, target, by: seen.append(by) or real(engine, target, by))
    svc = Svc(tmp_path, DBX_CONN)
    for remembered in (False, True):
        wait(svc, svc.platform_sql_start("profile:team:dev", "SELECT 1", confirmed=True, remembered=remembered)["run"]["id"])
    assert seen == ["this PC's user", "this PC's user (remembered choice)"]


# ---- saved queries for a platform warehouse (sql_queries_service.py)

def test_a_platform_query_names_its_platform_and_reads_back():
    from fabric_desktop import sql_queries_service as sq
    meta = {"title": "Revenue", "warehouse": "ANALYST_WH", "platform": "snowflake", "description": "", "sql": "SELECT 1"}
    text = sq.render(meta)
    assert text == "-- query: Revenue\n-- warehouse: ANALYST_WH\n-- platform: snowflake\n\nSELECT 1\n"
    assert sq.parse(text, "x") == meta


def test_a_platform_query_is_checked_before_it_is_written():
    from fabric_desktop import sql_queries_service as sq
    base = {"title": "A", "sql": "SELECT 1", "warehouse": "W"}
    assert sq.problem({**base, "platform": "databricks"}) == ""
    assert sq.problem({**base, "platform": "snowflake"}) == ""
    assert sq.problem({**base, "platform": "oracle"}).startswith("A saved query's platform is databricks or snowflake")
    assert sq.problem({"title": "A", "sql": "SELECT 1", "platform": "snowflake", "lakehouse": "L",
                       "lakehouse_id": "abc"}).startswith("A saved query belongs to a platform warehouse or a lakehouse")


def test_save_and_list_a_platform_query(tmp_path, monkeypatch):
    from pathlib import Path

    from fabric_desktop.service import Service
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    svc = Service(client_id="x", root=tmp_path / "app")
    svc.sql_query_save("mine", "Orders", "SELECT * FROM ORDERS", warehouse="ANALYST_WH", platform="snowflake")
    (q,) = svc.sql_queries_list()["queries"]
    assert (q["platform"], q["warehouse"], q["sql"]) == ("snowflake", "ANALYST_WH", "SELECT * FROM ORDERS")
    with pytest.raises(ValueError, match="platform is databricks or snowflake"):
        svc.sql_query_save("mine", "Bad", "SELECT 1", warehouse="W", platform="x")
