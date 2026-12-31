"""The calls behind Workspaces > Databricks > Jobs (DBX-003), against the Jobs API fake: validate sends
nothing and names a JSON mistake by line; create and run need the app's confirm, are sent once, and a bad
spec or id never spends it; one JobAuthoring is kept per workspace (each confirmed call brings its own
grant, so the single-use step is the app's dialog, as for other confirmed actions); the writes are audited and the reads aren't; and no answer carries the token."""
from __future__ import annotations

import datetime as dt
import json
from typing import Any

import pytest
import requests
from test_databricks_discovery import HOST, TOKEN, Resp
from test_databricks_job_authoring import GOOD, FakeJobs

from fabric_desktop import audit, server
from fabric_desktop import engines_service as es
from fabric_desktop.engines import databricks_auth as dba
from fabric_desktop.engines import databricks_job_authoring as ja
from fabric_desktop.engines.databricks_sql import Client

CONN = {"platform": "databricks", "id": "dev", "host": HOST, "credential": {"method": "cli-profile", "profile": "dev"}}
SPEC = json.dumps(GOOD)


class Svc(es.EnginesMixin):
    def __init__(self, ws: FakeJobs, conn: dict[str, Any] | None = None) -> None:
        self.ws, self.conn, self.made = ws, conn or CONN, 0

    def _connection(self, key: str) -> tuple[dict[str, Any], dict[str, Any], str]:
        return self.conn, {}, "Team"

    def _make_job_authoring(self, conn: dict[str, Any]) -> Any:
        self.made += 1
        tokens = dba.TokenProvider(HOST, lambda: (TOKEN, None), "test")
        return ja.JobAuthoring(Client(tokens, self.ws, sleep=lambda s: None), ja.Sender(tokens, self.ws, sleep=lambda s: None))


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    # Each confirm is its own grant. Two made in one tick of a coarse clock (about 16 ms on Windows) would be
    # equal, and the second would read as already used; a person can't confirm twice that fast, so the
    # clock here moves a second per confirm.
    from fabric_desktop.engines import authorization
    ticks = iter(range(10_000))
    start = authorization._now()
    monkeypatch.setattr(authorization, "_now", lambda: start + dt.timedelta(seconds=next(ticks)))
    es._JOB_AUTHORING.clear()
    dba._REFUSED.clear()
    yield
    es._JOB_AUTHORING.clear()
    dba._REFUSED.clear()


def test_validate_sends_nothing_and_shows_the_paused_body():
    ws = FakeJobs()
    out = Svc(ws).databricks_job_validate(SPEC)
    assert out["ok"] and out["sent"] is False and out["path"] == ja.CREATE_PATH and out["method"] == "POST"
    assert out["tasks"] == len(GOOD["tasks"]) and out["scheduled"] and out["name"] == "nightly sales"
    assert out["body"]["schedule"]["pause_status"] == "PAUSED" and ws.calls == []


def test_validate_names_a_json_mistake_by_line_and_column():
    out = Svc(FakeJobs()).databricks_job_validate('{\n  "name": "x",\n  "tasks": [\n}')
    assert not out["ok"] and out["problems"][0].startswith("The spec isn't valid JSON (") and "line 4" in out["problems"][0] and out["problems"][0].endswith("Fix it, then validate again.")


def test_validate_lists_each_problem():
    bad = dict(GOOD, schedule={"quartz_cron_expression": "0 0 2 * * ?", "timezone_id": "UTC", "pause_status": "UNPAUSED"}, cluster_spec={})
    out = Svc(FakeJobs()).databricks_job_validate(json.dumps(bad))
    assert not out["ok"] and len(out["problems"]) >= 2 and out["sent"] is False


def test_create_without_the_confirm_sends_nothing():
    ws = FakeJobs()
    out = Svc(ws).databricks_job_create("cli:dev", SPEC)
    assert not out["ok"] and "needs your confirm" in out["error"] and ws.posts() == []


def test_a_bad_spec_is_refused_before_the_confirm_is_spent():
    ws = FakeJobs()
    out = Svc(ws).databricks_job_create("cli:dev", json.dumps(dict(GOOD, name="")), confirmed=True)
    assert not out["ok"] and out["problems"] and ws.calls == []


def test_create_with_the_confirm_sends_one_paused_post():
    ws = FakeJobs()
    out = Svc(ws).databricks_job_create("cli:dev", SPEC, confirmed=True)
    assert out == {"ok": True, "host": HOST, "job_id": "4711", "name": "nightly sales", "paused": True, "note": ja.PAUSED_NOTE}
    assert len(ws.posts()) == 1 and ws.posts()[0]["json"]["schedule"]["pause_status"] == "PAUSED"


def test_create_after_a_timeout_says_check_first_and_isnt_sent_again():
    ws = FakeJobs([requests.ReadTimeout("slow")])
    out = Svc(ws).databricks_job_create("cli:dev", SPEC, confirmed=True)
    assert not out["ok"] and out["maybe_done"] and "Check the Jobs list for 'nightly sales'" in out["error"]
    assert len(ws.posts()) == 1


def test_run_sends_one_post_with_an_idempotency_token_and_keeps_a_given_one():
    ws = FakeJobs()
    svc = Svc(ws)
    out = svc.databricks_job_run("cli:dev", "4711", confirmed=True)
    assert out["ok"] and out["run_id"] == "9001" and out["idempotency_token"]
    again = svc.databricks_job_run("cli:dev", "4711", confirmed=True, idempotency_token=out["idempotency_token"])
    assert again["idempotency_token"] == out["idempotency_token"]
    assert [p["json"]["idempotency_token"] for p in ws.posts()] == [out["idempotency_token"]] * 2


def test_run_without_the_confirm_or_with_a_bad_id_sends_nothing():
    ws = FakeJobs()
    assert "needs your confirm" in Svc(ws).databricks_job_run("cli:dev", "4711")["error"]
    with pytest.raises(ValueError, match="A job ID is a number"):
        Svc(ws).databricks_job_run("cli:dev", "47; drop", confirmed=True)
    assert ws.calls == []


def test_after_a_timeout_the_run_keeps_its_token_so_it_can_be_started_again_safely():
    ws = FakeJobs([requests.ReadTimeout("slow")])
    out = Svc(ws).databricks_job_run("cli:dev", "4711", confirmed=True, idempotency_token="kf-abc")
    assert not out["ok"] and out["maybe_done"] and out["idempotency_token"] == "kf-abc"


def test_one_job_authoring_per_workspace_and_sign_in():
    ws = FakeJobs()
    svc = Svc(ws)
    svc.databricks_job_create("cli:dev", SPEC, confirmed=True)
    svc.databricks_job_run("cli:dev", "4711", confirmed=True)
    assert svc.made == 1
    svc.conn = CONN | {"credential": {"method": "cli-profile", "profile": "other"}}
    svc.databricks_job_run("cli:dev", "4711", confirmed=True)
    assert svc.made == 2
    svc.conn = CONN | {"credential": {"method": "oauth-m2m", "client_id": "a", "secret": "env:KF_A"}}
    svc.databricks_job_run("cli:dev", "4711", confirmed=True)
    svc.conn = CONN | {"credential": {"method": "oauth-m2m", "client_id": "b", "secret": "env:KF_A"}}
    svc.databricks_job_run("cli:dev", "4711", confirmed=True)
    assert svc.made == 4  # another service principal under the same method is another sign-in


def test_jobs_named_is_a_get():
    ws = FakeJobs()
    out = Svc(ws).databricks_jobs_named("cli:dev", "nightly sales")
    assert out["ok"] and out["jobs"][0]["job_id"] == "4711"
    assert [c["method"] for c in ws.calls] == ["GET"] and ws.calls[0]["params"]["name"] == "nightly sales"


def test_a_403_gives_databricks_reason_and_never_the_token():
    ws = FakeJobs([Resp(403, {"message": f"PERMISSION_DENIED for {TOKEN}"})])
    out = Svc(ws).databricks_job_create("cli:dev", SPEC, confirmed=True)
    assert out["status"] == 403 and not out["maybe_done"] and "Ask a workspace admin" in out["error"]
    assert TOKEN not in json.dumps(out)


def test_a_connection_that_isnt_a_workspace_is_refused_before_any_request():
    ws = FakeJobs()
    with pytest.raises(ValueError, match="isn't a Databricks workspace connection"):
        Svc(ws, {"platform": "snowflake", "id": "sf"}).databricks_job_create("profile:x:sf", SPEC, confirmed=True)
    assert ws.calls == []


def test_writes_are_audited_and_reads_are_not():
    for name in ("databricks_job_validate", "databricks_job_create", "databricks_job_run", "databricks_jobs_named"):
        assert name in es.METHODS and name in server.METHODS and name not in server.QUICK
    assert {"databricks_job_validate", "databricks_jobs_named"} <= audit.READ_ONLY
    assert not {"databricks_job_create", "databricks_job_run"} & audit.READ_ONLY
    line = audit.target({"connection": "cli:dev", "spec": SPEC, "confirmed": True, "idempotency_token": "kf-abc"})
    assert line == {"connection": "cli:dev", "spec": "(given)", "confirmed": True, "idempotency_token": "(given)"}
