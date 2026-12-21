"""PAR-003 screen: Settings > Connections' Check calls connection_check, which answers in the shared
result for Fabric's own sign-in, a Databricks connection and a Snowflake connection. Fakes only: no
platform is called. It reads only, so it isn't audited."""

from __future__ import annotations

import json
from typing import Any

import pytest
from test_connection_check import dbx_client
from test_databricks_discovery import FakeWorkspace
from test_snowflake_remote import CONN as SF_CONN

from fabric_desktop import audit, connection_check as cc, server
from fabric_desktop import engines_service as es
from fabric_desktop.engines import databricks_auth as dba
from fabric_desktop.engines import snowflake_remote as sr

DBX_CONN = {"platform": "databricks", "id": "dev", "host": "https://adb-1.2.azuredatabricks.net"}


class Svc(es.EnginesMixin):
    """The engine's mixin with this PC's connections, sign-in and Databricks client replaced by fakes."""

    def __init__(self, conns: dict[str, dict[str, Any]], account: dict[str, Any] | None = None,
                 fabric: Any = None, client: Any = None, client_error: str = "") -> None:
        self.conns, self.account, self.fabric, self.client, self.client_error = conns, account or {}, fabric, client, client_error

    def _connection(self, key: str) -> tuple[dict[str, Any], dict[str, Any], str]:
        if key not in self.conns:
            raise ValueError("Pick a connection from the list.")
        return self.conns[key], {}, "p"

    def _discovery_client(self, connection: dict[str, Any]) -> Any:
        if self.client_error:
            raise dba.DatabricksAuthError(self.client_error)
        return self.client

    def _saved_account(self) -> dict[str, Any]:
        return self.account

    def _quiet_fabric(self) -> Any:
        return self.fabric


class FakeFabric:
    def __init__(self) -> None:
        self.calls = 0

    def list_workspaces(self) -> list[dict[str, Any]]:
        self.calls += 1
        return [{"id": "w1", "displayName": "Sales"}, {"id": "w2", "displayName": "Finance"}]


def test_snowflake_check_is_the_shared_result_of_snowflakes_own_check(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []
    answer = {"signed_in": True, "identity": {"user": "SVC_ANALYTICS", "account": "AB12345", "available_roles": ["ANALYST"]},
              "checks": [{"field": "sign-in", "ok": True, "detail": "Signed in."},
                         {"field": "role", "ok": True, "detail": "Use role ANALYST."}], "problems": []}
    def fake_check(conn: dict[str, Any], client: Any = None, **kw: Any) -> dict[str, Any]:
        seen.append(conn)
        return answer

    monkeypatch.setattr(sr, "check_connection", fake_check)
    out = Svc({"profile:p:sf": SF_CONN}).connection_check("profile:p:sf")
    assert seen == [SF_CONN]
    assert out["schema"] == cc.SCHEMA and out["platform"] == "snowflake" and out["ok"]
    assert out["identity"] == "SVC_ANALYTICS" and out["scope"] == "role ANALYST" and out["can"] == ["Use role ANALYST."]


def test_databricks_check_runs_discovery_on_the_connections_client() -> None:
    out = Svc({"profile:p:dev": DBX_CONN}, client=dbx_client(FakeWorkspace())).connection_check("profile:p:dev")
    assert out["platform"] == "databricks" and out["signed_in"]
    assert out["scope"].startswith("workspace ")


def test_databricks_sign_in_that_cant_be_built_is_one_problem() -> None:
    out = Svc({"profile:p:dev": DBX_CONN}, client_error="Sign in with databricks auth login first.").connection_check("profile:p:dev")
    assert not out["signed_in"] and [p["field"] for p in out["problems"]] == [cc.SIGN_IN]
    assert "databricks auth login" in out["problems"][0]["reason"]


def test_fabric_check_uses_this_pcs_saved_sign_in_and_never_opens_one() -> None:
    fabric = FakeFabric()
    out = Svc({}, account={"username": "dev@contoso.com", "realm": "tenant-1"}, fabric=fabric).connection_check("fabric")
    assert fabric.calls == 1
    assert out["platform"] == "fabric" and out["signed_in"] and out["identity"] == "dev@contoso.com"
    assert out["native"]["tenant"] == "tenant-1" and out["scope"] == "2 Fabric workspaces"


def test_fabric_check_with_an_expired_sign_in_asks_to_sign_in_again() -> None:
    out = Svc({}, account={"username": "dev@contoso.com"}, fabric=None).connection_check("fabric")
    assert not out["signed_in"] and out["problems"] and out["problems"][0]["field"] == cc.SIGN_IN


def test_another_platform_or_an_unknown_key_is_refused() -> None:
    with pytest.raises(ValueError, match="can be checked"):
        Svc({"profile:p:x": {"platform": "fabric"}}).connection_check("profile:p:x")
    with pytest.raises(ValueError, match="Pick a connection"):
        Svc({}).connection_check("profile:p:nope")


def test_connection_check_is_an_rpc_that_reads_only() -> None:
    assert "connection_check" in server.METHODS and "connection_check" in es.METHODS
    assert "connection_check" in audit.READ_ONLY and not audit.audited("connection_check")
    assert "connection_check" not in server.QUICK


def test_a_result_never_carries_the_token(monkeypatch: pytest.MonkeyPatch) -> None:
    token = "eyJ" + "hbGciOiJSUzI1NiJ9" + ".eyJ" + "pc3MiOiJTRiJ9" + "." + "c2ln" * 6
    answer = {"signed_in": False, "identity": {}, "checks": [],
              "problems": [{"field": "sign-in", "message": f"Snowflake refused the token {token} (HTTP 401, code 390303)",
                            "fix": "Fix the sign-in in Settings > Connections, then check again."}]}
    monkeypatch.setattr(sr, "check_connection", lambda conn, client=None, **kw: answer)
    out = Svc({"profile:p:sf": SF_CONN}).connection_check("profile:p:sf")
    assert token not in json.dumps(out) and out["problems"][0]["code"] == "390303"
