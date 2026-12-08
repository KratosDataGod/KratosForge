"""DBX-004 engine side: start a Lakeflow pipeline update against a fake of the Pipelines API. Planning
sends nothing; start needs a fresh confirm for this action and workspace, reads the pipeline first and
sends nothing while an update is active, asks for the name typed back before a reset, is sent once with
repeatable=False and never again after a timeout or a 5xx, and no message carries a token."""

from __future__ import annotations

import copy
import datetime as dt

import pytest
import requests

from fabric_desktop.engines import authorization as auth
from fabric_desktop.engines import databricks_auth as dba
from fabric_desktop.engines import databricks_job_authoring as ja
from fabric_desktop.engines import databricks_pipeline_updates as pu
from fabric_desktop.engines.databricks_sql import Client

from test_databricks_discovery import HOST, TOKEN, Resp

NOW = dt.datetime(2026, 12, 3, 12, 0, tzinfo=dt.timezone.utc)
PID = "3f2a7c1e-0b1d-4c55-9a77-2d1f0e4b8c10"
UPDATES = f"{pu.PIPELINES}/{PID}/updates"


class FakePipelines:
    def __init__(self, answers=None, state="COMPLETED", name="sales_lakeflow"):
        self.calls = []
        self.answers = list(answers or [])
        self.state = state
        self.name = name

    def request(self, method, url, headers=None, timeout=None, json=None, params=None):
        path = url[len(HOST):]
        self.calls.append({"method": method, "path": path, "json": copy.deepcopy(json), "params": dict(params or {})})
        if method == "POST" and self.answers:
            answer = self.answers.pop(0)
            if isinstance(answer, BaseException):
                raise answer
            return answer
        if method == "GET" and path == f"{pu.PIPELINES}/{PID}":
            return Resp(body={"pipeline_id": PID, "name": self.name, "state": "IDLE",
                              "latest_updates": [{"update_id": "u-1", "state": self.state, "creation_time": "2026-12-03T11:00:00Z"}]})
        if method == "GET" and path == UPDATES:
            return Resp(body={"updates": [{"update_id": f"u-{i}", "state": "COMPLETED", "creation_time": 1764759600000 + i,
                                           "full_refresh": i == 0} for i in range(7)]})
        if method == "POST" and path == UPDATES:
            return Resp(body={"update_id": "a1b2c3d4-0000-4000-8000-000000000001"})
        return Resp(404, {"message": "no such path"})

    def posts(self):
        return [c for c in self.calls if c["method"] == "POST"]


def _updates(ws):
    tokens = dba.TokenProvider(HOST, lambda: (TOKEN, None), "test")
    return pu.PipelineUpdates(Client(tokens, ws, sleep=lambda s: None), ja.Sender(tokens, ws, sleep=lambda s: None),
                              now=lambda: NOW)


def _ok(engine=pu.UPDATE_ENGINE, at=NOW, target=HOST):
    return auth.confirmed(engine, target, "dev@contoso.com", now=at)


@pytest.fixture(autouse=True)
def _forget_refused():
    dba._REFUSED.clear()
    yield
    dba._REFUSED.clear()


# ---------------------------------------------------------------- plan


def test_plans_say_what_runs_and_what_resets_and_send_nothing():
    whole = pu.plan_update(PID)
    assert whole["ok"] and whole["body"] == {} and whole["resets"] is False and not whole["needs_typed_name"]
    assert whole["note"] == "Starts an update of the whole pipeline. It may start compute, which bills DBUs."
    some = pu.plan_update(PID, {"refresh_selection": ["orders"], "full_refresh_selection": ["customers"]})
    assert some["resets"] == ["customers"] and some["needs_typed_name"]
    assert some["note"].startswith("Starts an update of orders and customers, reset first.")
    assert pu.plan_update(PID, {"full_refresh": True})["note"].startswith("Starts an update of every table, reset first.")
    v = pu.plan_update(PID, {"validate_only": True, "development": True})
    assert v["body"] == {"validate_only": True, "development": True} and not v["needs_typed_name"]
    assert "materializes nothing" in v["note"]


@pytest.mark.parametrize("options, words", [
    ({"rewind_spec": {}}, "'rewind_spec'"),
    ({"replace_where_overrides": []}, "'replace_where_overrides'"),
    ({"reset_checkpoint_selection": ["f"]}, "'reset_checkpoint_selection'"),
    ({"full_refresh": "yes"}, "full_refresh is true or false"),
    ({"refresh_selection": []}, "one or more table names"),
    ({"refresh_selection": ["a", "A"]}, "twice"),
    ({"refresh_selection": ["a\nb"]}, "printable"),
    ({"refresh_selection": ["t"] * 0 + [f"t{i}" for i in range(101)]}, "at most 100"),
    ({"refresh_selection": ["a"], "full_refresh_selection": ["a"]}, "in both"),
    ({"full_refresh": True, "refresh_selection": ["a"]}, "isn't sent with a selection"),
    ({"validate_only": True, "full_refresh_selection": ["a"]}, "materializes nothing"),
    (["orders"], "mapping"),
])
def test_options_this_version_does_not_send_are_refused_by_name(options, words):
    out = pu.plan_update(PID, options)
    assert not out["ok"] and any(words in p for p in out["problems"]), out["problems"]


@pytest.mark.parametrize("pid", ["", "../jobs", "a b", "x" * 65, None, 7])
def test_a_bad_pipeline_id_is_refused(pid):
    with pytest.raises(ValueError, match="pipeline ID"):
        pu.plan_update(pid)


# ---------------------------------------------------------------- start


def test_start_reads_the_pipeline_then_sends_one_post_with_repeatable_false(monkeypatch):
    seen = []
    real = ja.send_remote
    monkeypatch.setattr(ja, "send_remote", lambda send, repeatable, sleep: seen.append(repeatable) or real(send, repeatable, sleep))
    ws = FakePipelines()
    out = _updates(ws).start(PID, _ok(), {"refresh_selection": ["orders"]})
    assert out["ok"] and out["update_id"] == "a1b2c3d4-0000-4000-8000-000000000001" and out["name"] == "sales_lakeflow"
    assert [(c["method"], c["path"]) for c in ws.calls] == [("GET", f"{pu.PIPELINES}/{PID}"), ("POST", UPDATES)]
    assert ws.posts()[0]["json"] == {"refresh_selection": ["orders"]} and seen == [False]


@pytest.mark.parametrize("state", pu.ACTIVE)
def test_an_active_update_means_nothing_is_sent(state):
    ws = FakePipelines(state=state)
    with pytest.raises(ja.JobsError, match="already has an update") as e:
        _updates(ws).start(PID, _ok())
    assert ws.posts() == [] and "Nothing was sent" in str(e.value)


def test_a_reset_needs_the_name_typed_back_exactly():
    ws = FakePipelines()
    up = _updates(ws)
    for typed in ("", "Sales_Lakeflow", "sales_lakeflow "):
        with pytest.raises(ja.JobsError, match="type the pipeline's name exactly"):
            up.start(PID, _ok(at=NOW - dt.timedelta(seconds=len(typed) + 1)), {"full_refresh": True}, typed)
    assert ws.posts() == []
    out = up.start(PID, _ok(), {"full_refresh_selection": ["orders"]}, "sales_lakeflow")
    assert out["resets"] == ["orders"] and ws.posts()[0]["json"] == {"full_refresh_selection": ["orders"]}


def test_a_reset_on_a_pipeline_with_no_name_is_refused():
    ws = FakePipelines(name="")
    with pytest.raises(ja.JobsError, match="type the pipeline's name"):
        _updates(ws).start(PID, _ok(), {"full_refresh": True}, "")
    assert ws.posts() == []


@pytest.mark.parametrize("authorization, words", [
    (None, "needs your confirm"),
    (auth.RemoteAuthorization(pu.UPDATE_ENGINE, HOST, "dev@contoso.com", "policy",
                              NOW + dt.timedelta(minutes=auth.CONFIRM_MINUTES)), "needs your confirm"),
    (_ok(engine=ja.RUN_ENGINE), "another action or workspace"),
    (_ok(target="https://adb-999.9.azuredatabricks.net"), "another action or workspace"),
    (_ok(at=NOW - dt.timedelta(seconds=ja.CONFIRM_SECONDS + 1)), "more than 2 minutes old"),
])
def test_start_needs_a_fresh_confirm_for_this_action_and_workspace(authorization, words):
    ws = FakePipelines()
    with pytest.raises(auth.RemoteNotAuthorized, match=words):
        _updates(ws).start(PID, authorization)
    assert ws.calls == []


def test_one_confirm_starts_one_update():
    ws = FakePipelines()
    up = _updates(ws)
    ok = _ok()
    up.start(PID, ok)
    with pytest.raises(auth.RemoteNotAuthorized, match="already used once"):
        up.start(PID, ok)
    assert len(ws.posts()) == 1


@pytest.mark.parametrize("answer", [Resp(503), requests.ReadTimeout("read timed out"), Resp(200, {"nothing": 1})])
def test_after_a_5xx_or_timeout_it_may_have_started_and_is_not_sent_again(answer):
    ws = FakePipelines([answer])
    with pytest.raises(ja.JobsError, match="may have started") as e:
        _updates(ws).start(PID, _ok())
    assert e.value.maybe_done and len(ws.posts()) == 1 and "Check the updates of 'sales_lakeflow'" in str(e.value)


@pytest.mark.parametrize("status, words", [(400, "Check the options"), (403, "CAN RUN"), (404, "pipeline ID"),
                                           (409, "already running")])
def test_a_refusal_names_its_next_step_and_nothing_started(status, words):
    ws = FakePipelines([Resp(status, {"message": "refused"})])
    with pytest.raises(ja.JobsError, match=words) as e:
        _updates(ws).start(PID, _ok())
    assert not e.value.maybe_done and "Nothing was created or started" in str(e.value)


def test_job_authorings_hints_are_untouched_by_a_pipeline_instance():
    _updates(FakePipelines()).start(PID, _ok())
    assert set(ja._HINTS) == {ja.CREATE_PATH, ja.RUN_NOW_PATH}


def test_no_message_ever_carries_the_token():
    for answer in (Resp(400, {"message": f"bad {TOKEN}"}), Resp(500, {"message": TOKEN}), requests.ReadTimeout(TOKEN),
                   requests.ConnectionError(TOKEN)):
        with pytest.raises(ja.JobsError) as e:
            _updates(FakePipelines([answer])).start(PID, _ok())
        assert TOKEN not in str(e.value)


def test_recent_updates_reads_at_most_five_with_a_get():
    ws = FakePipelines()
    rows = _updates(ws).recent_updates(PID)
    assert len(rows) == pu.RECENT and rows[0] == {"update_id": "u-0", "state": "COMPLETED", "created": 1764759600000,
                                                   "full_refresh": True, "validate_only": False}
    assert ws.calls == [{"method": "GET", "path": UPDATES, "json": None, "params": {"max_results": "5"}}]
