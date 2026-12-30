"""Running now and Stop (PB-150, WR-1142): fakes only, nothing reaches Fabric. The connection is a fake that answers
the DMV reads and records every statement, so the tests see exactly what would be sent."""

from datetime import datetime, timedelta, timezone

import pytest

from fabric_desktop import app_settings, audit, server
from fabric_desktop import warehouse_running_service as wrs
from fabric_desktop.service import Service

WS = "11111111-2222-3333-4444-555555555555"
WH = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
NOW = datetime.now(timezone.utc)
ME = ("me@contoso.com", "mssql-python")


def row(session, who, program, *, request=1, elapsed=1000, status="running", command="SELECT 1", blocked_by=0,
        open_tx=0, reader=0, started=None):
    return (session, request, started or NOW - timedelta(milliseconds=elapsed), elapsed, status, command, blocked_by,
            "LCK_M_X" if blocked_by else None, open_tx, who, program, reader)


class FakeCursor:
    def __init__(self, con):
        self.con = con
        self.last = None

    def execute(self, sql, *params):
        self.con.sent.append((sql, params))
        if sql == wrs.ADMIN_SQL and not self.con.admin:
            raise RuntimeError("The user does not have permission to perform this action. (297)")
        if sql.startswith("KILL") and self.con.kill_error:
            raise RuntimeError(self.con.kill_error)
        self.last = sql, params
        return self

    def fetchone(self):
        sql, params = self.last
        if sql == wrs.ME_SQL:
            return ME
        if sql == wrs.SESSION_SQL:
            return self.con.sessions.get(params[0])
        return None

    def fetchall(self):
        sql, _ = self.last
        if sql == wrs.ADMIN_SQL:
            return [(3,)]
        return list(self.con.rows)


class FakeCon:
    def __init__(self, rows=(), admin=True, sessions=None, kill_error=""):
        self.rows, self.admin, self.sessions, self.kill_error = rows, admin, sessions or {}, kill_error
        self.sent, self.closed, self.autocommit, self.timeout = [], False, False, 0

    def cursor(self):
        return FakeCursor(self)

    def close(self):
        self.closed = True


_REAL_CONNECT = Service._wh_running_connect  # saved before the fixture fakes it


@pytest.fixture
def svc(tmp_path, monkeypatch):
    s = Service(root=tmp_path / "app")
    s.con = FakeCon()
    s.prod = False
    monkeypatch.setattr(Service, "_wh_running_connect", lambda self, ws, item, kind: (self.con, "SalesWH"))
    monkeypatch.setattr(Service, "_prod_marked", lambda self, ws: self.prod)
    monkeypatch.setattr(Service, "_wh_running_workspace", lambda self, ws: "Finance Prod")
    real = app_settings.load()
    s.writes = {"value": True, "source": "default"}
    monkeypatch.setattr(app_settings, "load", lambda: real | {"sql_warehouse_writes": s.writes})
    return s


def kills(con):
    return [sql for sql, _ in con.sent if sql.startswith("KILL")]


def test_both_methods_are_on_the_rpc_surface_and_stop_fails_closed():
    assert {"wh_running", "wh_running_stop"} <= server.METHODS
    assert audit.fails_closed("wh_running_stop", {})
    assert not audit.fails_closed("wh_running", {})


def test_an_admin_sees_everyone_longest_first_without_the_reads_own_request(svc):
    svc.con = FakeCon([
        row(90, "sam@contoso.com", "Power BI", elapsed=185_000, status="suspended", blocked_by=71),
        row(71, "dana@contoso.com", "DMS_user", elapsed=2_892_000, command="UPDATE dbo.FactSales SET Amount = 1", open_tx=1),
        row(83, "etl@contoso.com", "Pipeline", elapsed=760_000, blocked_by=71),
        row(95, "me@contoso.com", "mssql-python", elapsed=9_000),
        row(99, "me@contoso.com", "mssql-python", reader=1),
    ])
    out = svc.wh_running(WS, WH)
    assert out["everyone"] is True and out["warehouse"] == "SalesWH" and out["prod"] is False
    assert [r["session"] for r in out["rows"]] == [71, 83, 90, 95]
    blocker = out["rows"][0]
    assert blocker["blocking"] == 2 and blocker["from"] == "Fabric query editor" and blocker["open_transactions"] == 1
    assert out["rows"][1]["status"] == "blocked" and out["rows"][1]["blocked_by"] == 71
    mine = out["rows"][3]
    assert mine["mine"] and mine["this_app"] and mine["from"] == "KratosForge"
    assert svc.con.closed and svc.con.autocommit is True and svc.con.timeout == wrs.QUERY_TIMEOUT_S
    assert out["stop_allowed"] is True and out["stop_off"] == ""
    assert not kills(svc.con)


def test_someone_who_isnt_an_admin_is_told_they_see_only_their_own(svc):
    svc.con = FakeCon([row(95, "me@contoso.com", "mssql-python")], admin=False)
    out = svc.wh_running(WS, WH)
    assert out["everyone"] is False and len(out["rows"]) == 1


def test_an_idle_session_holding_a_transaction_is_listed_with_its_age(svc):
    started = NOW - timedelta(minutes=10)
    svc.con = FakeCon([(71, None, started, None, "sleeping", None, 0, None, 1, "dana@contoso.com", "SSMS", 0)])
    r = svc.wh_running(WS, WH)["rows"][0]
    assert r["status"] == "idle" and r["elapsed_ms"] >= 600_000 and r["query"] == ""


def test_a_long_query_is_cut_and_says_so(svc):
    svc.con = FakeCon([row(71, "dana@contoso.com", "x", command="S" * (wrs.QUERY_SHOWN + 5))])
    r = svc.wh_running(WS, WH)["rows"][0]
    assert len(r["query"]) == wrs.QUERY_SHOWN and r["query_cut"]


def test_stop_runs_one_kill_of_the_checked_session(svc):
    svc.con = FakeCon(sessions={71: ("dana@contoso.com", "DMS_user")})
    out = svc.wh_running_stop(WS, WH, 71, "dana@contoso.com", confirm=True)
    assert out == {"session": 71, "stopped": True, "warehouse": "SalesWH"}
    assert kills(svc.con) == ["KILL 71"] and svc.con.closed


@pytest.mark.parametrize("session", [0, -1, 32768, True, "71", "71; DROP TABLE x", 7.1, None])
def test_only_a_session_number_is_taken(svc, session):
    with pytest.raises(ValueError):
        svc.wh_running_stop(WS, WH, session, "dana@contoso.com", confirm=True)
    assert not svc.con.sent


def test_stop_needs_the_confirm(svc):
    with pytest.raises(PermissionError):
        svc.wh_running_stop(WS, WH, 71, "dana@contoso.com")
    assert not svc.con.sent


def test_a_session_now_someone_elses_isnt_stopped(svc):
    svc.con = FakeCon(sessions={71: ("sam@contoso.com", "Power BI")})
    with pytest.raises(PermissionError, match="now belongs to sam@contoso.com, not dana@contoso.com"):
        svc.wh_running_stop(WS, WH, 71, "dana@contoso.com", confirm=True)
    assert not kills(svc.con)


def test_a_session_that_ended_says_so_and_stops_nothing(svc):
    out = svc.wh_running_stop(WS, WH, 71, "dana@contoso.com", confirm=True)
    assert out["stopped"] is False and "already ended" in out["note"]
    assert not kills(svc.con)


def test_this_apps_own_session_is_cancelled_in_the_editor_not_stopped(svc):
    svc.con = FakeCon(sessions={95: ME})
    with pytest.raises(PermissionError, match="Cancel it in the Query tab"):
        svc.wh_running_stop(WS, WH, 95, "ME@contoso.com", confirm=True)
    assert not kills(svc.con)


def test_your_own_session_from_another_program_can_be_stopped(svc):
    svc.con = FakeCon(sessions={60: ("me@contoso.com", "DMS_user")})
    assert svc.wh_running_stop(WS, WH, 60, "me@contoso.com", confirm=True)["stopped"]


@pytest.mark.parametrize("typed", ["", "saleswh", "SalesWH ", "Finance Prod"])
def test_in_prod_the_warehouses_name_must_be_typed_exactly(svc, typed):
    svc.prod = True
    svc.con = FakeCon(sessions={71: ("dana@contoso.com", "DMS_user")})
    with pytest.raises(PermissionError, match="Finance Prod is a Prod workspace.*SalesWH"):
        svc.wh_running_stop(WS, WH, 71, "dana@contoso.com", confirm=True, confirm_name=typed)
    assert not kills(svc.con) and svc.con.closed


def test_in_prod_the_typed_name_stops_it(svc):
    svc.prod = True
    svc.con = FakeCon(sessions={71: ("dana@contoso.com", "DMS_user")})
    assert svc.wh_running_stop(WS, WH, 71, "dana@contoso.com", confirm=True, confirm_name="SalesWH")["stopped"]
    assert kills(svc.con) == ["KILL 71"]


def test_a_refused_kill_says_only_an_admin_can(svc):
    svc.con = FakeCon(sessions={71: ("dana@contoso.com", "x")},
                      kill_error="User does not have permission to use the KILL statement. (6102)")
    with pytest.raises(PermissionError, match="Only a workspace Admin"):
        svc.wh_running_stop(WS, WH, 71, "dana@contoso.com", confirm=True)


def test_any_other_kill_error_is_raised_as_it_is(svc):
    svc.con = FakeCon(sessions={71: ("dana@contoso.com", "x")}, kill_error="Query timeout expired. (0)")
    with pytest.raises(RuntimeError, match="Query timeout expired"):
        svc.wh_running_stop(WS, WH, 71, "dana@contoso.com", confirm=True)
    assert svc.con.closed


def test_a_session_that_ends_just_before_kill_is_reported_as_ended(svc):
    svc.con = FakeCon(sessions={71: ("dana@contoso.com", "x")}, kill_error="Process ID 71 is not an active process ID. (6106)")
    out = svc.wh_running_stop(WS, WH, 71, "dana@contoso.com", confirm=True)
    assert out == {"session": 71, "stopped": False, "note": "Session 71 has already ended, so there was nothing to stop."}
    assert svc.con.closed


def test_the_read_is_not_audited_but_stop_is():
    assert not audit.audited("wh_running")  # polled every 15 s; an audit line each time would bury the stops
    assert audit.audited("wh_running_stop") and "wh_running_stop" in audit.FAIL_CLOSED


def test_each_half_of_the_read_keeps_its_own_500_in_order():
    running, idle = wrs.READ_SQL.split("UNION ALL")
    assert "TOP (500)" in running and "ORDER BY r.total_elapsed_time DESC) AS running" in running
    assert "TOP (500)" in idle and "ORDER BY s.last_request_start_time) AS idle" in idle


@pytest.mark.parametrize("source, by", [("policy", " by your organization. Ask IT if you need to stop sessions"),
                                        ("user", ". Turn them on there to stop a session")])
def test_with_warehouse_changes_off_nothing_is_stopped_and_nothing_connects(svc, monkeypatch, source, by):
    svc.writes = {"value": False, "source": source}
    monkeypatch.setattr(Service, "_wh_running_connect", lambda self, ws, item, kind: pytest.fail("connected"))
    with pytest.raises(PermissionError) as err:
        svc.wh_running_stop(WS, WH, 71, "dana@contoso.com", confirm=True)
    assert str(err.value) == ("Stopping a session changes the warehouse, and warehouse changes are turned off in "
                              f"Settings > SQL{by}. Nothing was stopped.")


def test_with_warehouse_changes_off_the_list_still_reads_and_says_stop_is_off(svc):
    svc.writes = {"value": False, "source": "policy"}
    svc.con = FakeCon([row(71, "dana@contoso.com", "x")])
    out = svc.wh_running(WS, WH)
    assert len(out["rows"]) == 1 and out["stop_allowed"] is False
    assert out["stop_off"].endswith("turned off in Settings > SQL by your organization. Ask IT if you need to stop sessions.")


def test_the_connection_is_tried_once_with_a_short_login(svc, monkeypatch):
    from fabric_desktop import warehouse
    seen = {}
    monkeypatch.setattr(warehouse, "resolve", lambda fabric, ref: warehouse.Endpoint("x.datawarehouse.fabric.microsoft.com", "SalesWH"))
    monkeypatch.setattr(warehouse, "connect", lambda server, db, token, login_timeout: seen.update(t=login_timeout) or FakeCon())
    monkeypatch.setattr(warehouse, "open_connection", lambda *a, **k: pytest.fail("retried open_connection"))
    monkeypatch.setattr(Service, "auth", property(lambda self: type("A", (), {"warehouse_token": staticmethod(lambda: "tok")})()))
    monkeypatch.setattr(Service, "fabric", property(lambda self: None))
    con, name = _REAL_CONNECT(svc, WS, WH, "warehouse")  # the real connection maker, with Fabric and the driver faked
    assert name == "SalesWH" and seen == {"t": wrs.LOGIN_TIMEOUT_S}
