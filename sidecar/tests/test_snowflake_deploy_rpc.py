"""The calls behind Snowflake plan and deploy (PB-143): snowflake_deploy_plan reads only and is in the read-only
list; snowflake_deploy to a connection the profile maps to prod needs the typed target and an audit line written
first, and sends nothing when that line can't be written. Against a fake SQL API client."""

from __future__ import annotations

from typing import Any

from test_snowflake_deploy import VIEW, FakeClient, project

from fabric_desktop import audit
from fabric_desktop import engines_service as es

CONN = {"platform": "snowflake", "id": "sf", "account": "myorg-myaccount", "user": "jdoe", "role": "DEPLOYER",
        "database": "SALES", "schema": "RAW"}


class Profiles:
    def __init__(self, env: str):
        self.env = env

    def load(self, name: str) -> dict[str, Any]:
        return {"id": name, "connections": [CONN], "environments": {self.env: {"sf": {}}} if self.env else {}}


class Audit:
    def __init__(self, broken: bool = False):
        self.lines: list[tuple[str, str, dict[str, Any]]] = []
        self.broken = broken

    def record(self, action: str, outcome: str, seconds: float, params: dict[str, Any] | None = None) -> None:
        if self.broken:
            raise OSError("disk full")
        self.lines.append((action, outcome, params or {}))


class Svc(es.EnginesMixin):
    def __init__(self, fake: FakeClient, env: str = "", audit_log: Audit | None = None) -> None:
        self.fake, self.env = fake, env
        if audit_log is not None:
            self.audit = audit_log

    def _connection(self, key: str) -> tuple[dict[str, Any], dict[str, Any], str]:
        return CONN, {}, "Team"

    def _profiles(self) -> Any:
        return Profiles(self.env)

    def _snowflake_client(self, connection: dict[str, Any]) -> Any:
        return self.fake


KEY = "profile:team:sf"


def test_both_calls_are_methods_and_only_the_plan_is_read_only():
    assert {"snowflake_deploy_plan", "snowflake_deploy"} <= es.METHODS
    assert "snowflake_deploy_plan" in audit.READ_ONLY and "snowflake_deploy" not in audit.READ_ONLY


def test_a_plan_reads_only_and_says_the_environment(tmp_path):
    fake = FakeClient()
    out = Svc(fake, env="test").snowflake_deploy_plan(KEY, project(tmp_path, {"v.sql": VIEW}), "sales", "raw")
    assert out["ok"] and out["environment"] == "test" and not out["production"]
    assert fake.changes() == []


def test_a_prod_connection_needs_the_typed_target_and_records_first(tmp_path):
    folder = project(tmp_path, {"v.sql": VIEW})
    fake, log = FakeClient(), Audit()
    svc = Svc(fake, env="prod", audit_log=log)
    seen = svc.snowflake_deploy_plan(KEY, folder, "sales", "raw")
    assert seen["production"] and seen["needs_typed_confirm"]
    assert svc.snowflake_deploy(KEY, folder, "sales", "raw", seen["digest"])["needs_typed_confirm"]
    assert fake.changes() == [] and log.lines == []
    done = svc.snowflake_deploy(KEY, folder, "sales", "raw", seen["digest"], "SALES.RAW")
    assert done["ok"] and len(fake.changes()) == 1
    assert log.lines[0][:2] == ("snowflake_deploy", "started") and log.lines[0][2]["target"] == "SALES.RAW"


def test_a_prod_deploy_that_cant_be_recorded_sends_nothing(tmp_path):
    folder = project(tmp_path, {"v.sql": VIEW})
    for log in (Audit(broken=True), None):
        fake = FakeClient()
        svc = Svc(fake, env="prod", audit_log=log)
        seen = svc.snowflake_deploy_plan(KEY, folder, "sales", "raw")
        out = svc.snowflake_deploy(KEY, folder, "sales", "raw", seen["digest"], "SALES.RAW")
        assert not out["ok"] and "nothing was sent" in out["message"] and fake.changes() == []


def test_a_connection_in_prod_anywhere_counts_as_prod(tmp_path):
    class Both(Svc):
        def _profiles(self) -> Any:
            class P:
                def load(self, name: str) -> dict[str, Any]:
                    return {"environments": {"test": {"sf": {}}}, "deploy": {"prod": {"sf": {}}}}
            return P()
    out = Both(FakeClient()).snowflake_deploy_plan(KEY, project(tmp_path, {"v.sql": VIEW}), "sales", "raw")
    assert out["production"]


def test_folder_and_statement_problems_come_back_as_errors(tmp_path):
    out = Svc(FakeClient()).snowflake_deploy_plan(KEY, str(tmp_path / "missing"), "sales", "raw")
    assert out == {"ok": False, "error": "Pick the project folder that holds the Snowflake .sql files."}
    bad = project(tmp_path, {"x.sql": "SELECT 1"})
    assert "isn't a CREATE statement" in Svc(FakeClient()).snowflake_deploy_plan(KEY, bad, "sales", "raw")["error"]
