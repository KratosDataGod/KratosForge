"""DBX-003 engine side: validate, plan, create and start Databricks jobs against a fake of the Jobs API 2.2.
Validate and plan send nothing; create and run-now need a fresh confirm for this action and workspace,
are sent once with repeatable=False, never again after a timeout or a 5xx, and no message carries a token."""

from __future__ import annotations

import copy
import datetime as dt
import json

import pytest
import requests

from fabric_desktop.engines import authorization as auth
from fabric_desktop.engines import databricks_auth as dba
from fabric_desktop.engines import databricks_job_authoring as ja

from test_databricks_discovery import HOST, TOKEN, Resp

NOW = dt.datetime(2026, 11, 23, 12, 0, tzinfo=dt.timezone.utc)

GOOD = {
    "name": "nightly sales",
    "tasks": [
        {"task_key": "bronze", "notebook_task": {"notebook_path": "/Workspace/Users/dev@contoso.com/bronze",
                                                 "base_parameters": {"day": "today"}},
         "job_cluster_key": "main"},
        {"task_key": "gold", "depends_on": [{"task_key": "bronze"}],
         "sql_task": {"warehouse_id": "wh-1", "file": {"path": "/Workspace/Users/dev@contoso.com/gold.sql"}}},
        {"task_key": "score", "depends_on": [{"task_key": "gold"}],
         "python_wheel_task": {"package_name": "scoring", "entry_point": "main", "parameters": ["--fast"]},
         "environment_key": "py"},
        {"task_key": "serverless_nb", "notebook_task": {"notebook_path": "/Workspace/Shared/report"}},
        {"task_key": "on_cluster", "notebook_task": {"notebook_path": "/Workspace/Shared/x"},
         "existing_cluster_id": "0101-abc", "libraries": [{"pypi": {"package": "pyyaml"}}]},
    ],
    "job_clusters": [{"job_cluster_key": "main", "new_cluster": {"spark_version": "16.4.x-scala2.12",
                                                                 "node_type_id": "Standard_D4ds_v5", "num_workers": 2}}],
    "environments": [{"environment_key": "py", "spec": {"environment_version": "2", "dependencies": ["scoring==1.0"]}}],
    "schedule": {"quartz_cron_expression": "0 0 2 * * ?", "timezone_id": "UTC", "pause_status": "PAUSED"},
    "max_concurrent_runs": 1,
    "tags": {"team": "sales"},
}


def _bad(**change):
    spec = copy.deepcopy(GOOD)
    for k, v in change.items():
        if v is None:
            spec.pop(k)
        else:
            spec[k] = v
    return spec


class FakeJobs:
    def __init__(self, answers=None):
        self.calls = []
        self.answers = list(answers or [])

    def request(self, method, url, headers=None, timeout=None, json=None, params=None):
        self.calls.append({"method": method, "path": url[len(HOST):], "json": copy.deepcopy(json),
                           "params": dict(params or {}), "auth": (headers or {}).get("Authorization")})
        if self.answers:
            answer = self.answers.pop(0)
            if isinstance(answer, BaseException):
                raise answer
            return answer
        path = url[len(HOST):]
        if path == ja.CREATE_PATH:
            return Resp(body={"job_id": 4711})
        if path == ja.RUN_NOW_PATH:
            return Resp(body={"run_id": 9001, "number_in_job": 9001})
        if path == ja.LIST_PATH:
            return Resp(body={"jobs": [{"job_id": 4711, "settings": {"name": "nightly sales"}, "created_time": 1}]})
        return Resp(404, {"message": "no such path"})

    def posts(self):
        return [c for c in self.calls if c["method"] == "POST"]


def _authoring(ws, sign_in_again=""):
    tokens = dba.TokenProvider(HOST, lambda: (TOKEN, None), "test", sign_in_again=sign_in_again)
    from fabric_desktop.engines.databricks_sql import Client
    return ja.JobAuthoring(Client(tokens, ws, sleep=lambda s: None), ja.Sender(tokens, ws, sleep=lambda s: None),
                           now=lambda: NOW)


def _ok(engine, at=NOW, target=HOST):
    return auth.confirmed(engine, target, "dev@contoso.com", now=at)


@pytest.fixture(autouse=True)
def _forget_refused():
    dba._REFUSED.clear()
    yield
    dba._REFUSED.clear()


# ---------------------------------------------------------------- validate and plan


def test_validate_accepts_a_good_spec_with_every_supported_compute():
    out = ja.validate_job(GOOD)
    assert out == {"ok": True, "problems": [], "tasks": 5, "scheduled": True, "note": ja.PAUSED_NOTE}
    assert ja.validate_job({"name": "one", "tasks": [{"task_key": "t", "notebook_task": {"notebook_path": "/Shared/a"}}]})["ok"]


@pytest.mark.parametrize("spec, words", [
    (_bad(run_as={"user_name": "x"}), "'run_as'"),
    (_bad(git_source={"git_url": "x"}), "'git_source'"),
    (_bad(name=None), "name"),
    (_bad(tasks=[]), "tasks list"),
    (_bad(tasks=[{"task_key": "a b", "notebook_task": {"notebook_path": "/x"}}]), "task_key"),
    (_bad(tasks=[{"task_key": "a", "notebook_task": {"notebook_path": "/x"}, "spark_python_task": {}}]), "'spark_python_task'"),
    (_bad(tasks=[{"task_key": "a"}]), "exactly one of notebook_task"),
    (_bad(tasks=[{"task_key": "a", "notebook_task": {"notebook_path": "x"}}]), "full workspace path"),
    (_bad(tasks=[{"task_key": "a", "notebook_task": {"notebook_path": "/x", "source": "GIT"}}]), "WORKSPACE"),
    (_bad(tasks=[{"task_key": "a", "notebook_task": {"notebook_path": "/x"}, "job_cluster_key": "nope"}]), "doesn't define"),
    (_bad(tasks=[{"task_key": "a", "python_wheel_task": {"package_name": "p"}}]), "needs a job_cluster_key"),
    (_bad(tasks=[{"task_key": "a", "sql_task": {"warehouse_id": "w", "query": {"query_id": "q"}},
                  "existing_cluster_id": "c"}]), "runs on its warehouse_id"),
    (_bad(tasks=[{"task_key": "a", "sql_task": {"warehouse_id": "w", "dashboard": {"dashboard_id": "d"}}}]), "'dashboard'"),
    (_bad(tasks=[{"task_key": "a", "notebook_task": {"notebook_path": "/x"}},
                 {"task_key": "a", "notebook_task": {"notebook_path": "/y"}}]), "own task_key"),
    (_bad(tasks=[{"task_key": "a", "notebook_task": {"notebook_path": "/x"}, "depends_on": [{"task_key": "b"}]},
                 {"task_key": "b", "notebook_task": {"notebook_path": "/y"}, "depends_on": [{"task_key": "a"}]}]), "circle"),
    (_bad(tasks=[{"task_key": "a", "notebook_task": {"notebook_path": "/x"}, "depends_on": [{"task_key": "z"}]}]),
     "isn't another task"),
    (_bad(tasks=[{"task_key": "a", "notebook_task": {"notebook_path": "/x"}, "libraries": [{"whl": "/a.whl"}]}]),
     "serverless"),
    (_bad(job_clusters=[{"job_cluster_key": "main", "new_cluster": {"spark_version": "16.4", "node_type_id": "n",
                                                                     "num_workers": 1, "init_scripts": []}}]), "'init_scripts'"),
    (_bad(job_clusters=[{"job_cluster_key": "main", "new_cluster": {"spark_version": "16.4", "node_type_id": "n"}}]),
     "num_workers or autoscale"),
    (_bad(environments=[{"environment_key": "py", "spec": {}}]), "environment_version"),
    (_bad(schedule={"quartz_cron_expression": "0 2 * *", "timezone_id": "UTC"}), "6 or 7 fields"),
    (_bad(schedule={"quartz_cron_expression": "0 0 2 * * ?", "timezone_id": "UTC", "pause_status": "OFF"}), "PAUSED"),
    (_bad(max_concurrent_runs=0), "max_concurrent_runs"),
    (_bad(max_concurrent_runs=1001), "max_concurrent_runs"),
    (_bad(max_concurrent_runs=True), "max_concurrent_runs"),
    (_bad(tags={f"t{i}": "v" for i in range(26)}), "at most 25 tags"),
    (_bad(tags={"team": 1}), "tags"),
    ("not a spec", "object"),
])
def test_validate_refuses_a_bad_spec_by_name_with_a_next_step(spec, words):
    out = ja.validate_job(spec)
    assert out["ok"] is False
    assert any(words in p for p in out["problems"]), out["problems"]
    assert out["error"].endswith("Fix the spec and validate it again. Nothing was sent.")
    for p in out["problems"]:
        assert p.endswith("."), p
        assert ";" not in p


def test_plan_sends_nothing_and_shows_the_request():
    ws = FakeJobs()
    _authoring(ws)
    plan = ja.plan_create(GOOD)
    assert plan["ok"] and plan["sent"] is False
    assert (plan["method"], plan["path"], plan["body"]) == ("POST", "/api/2.2/jobs/create", GOOD)
    assert plan["body"] is not GOOD
    assert ja.plan_create({"name": "x"})["sent"] is False
    assert ws.calls == []


# ---------------------------------------------------------------- confirm


@pytest.mark.parametrize("make", [
    lambda: None,
    lambda: "yes",
    lambda: auth.RemoteAuthorization(ja.CREATE_ENGINE, HOST, "policy", "policy:dev", NOW + dt.timedelta(minutes=60)),
    lambda: _ok(ja.RUN_ENGINE),                                   # a confirm for the other action
    lambda: _ok(ja.CREATE_ENGINE, target="https://adb-1.1.azuredatabricks.net"),
    lambda: _ok(ja.CREATE_ENGINE, at=NOW - dt.timedelta(minutes=5)),   # too old
    lambda: _ok(ja.CREATE_ENGINE, at=NOW - dt.timedelta(minutes=61)),  # expired
])
def test_create_refuses_without_a_fresh_confirm_for_this_action_and_workspace(make):
    ws = FakeJobs()
    with pytest.raises(auth.RemoteNotAuthorized, match="Nothing was sent"):
        _authoring(ws).create_job(GOOD, make())
    assert ws.calls == []


@pytest.mark.parametrize("make", [
    lambda: None,
    lambda: _ok(ja.CREATE_ENGINE),
    lambda: auth.RemoteAuthorization(ja.RUN_ENGINE, HOST, "policy", "policy:dev", NOW + dt.timedelta(minutes=60)),
    lambda: _ok(ja.RUN_ENGINE, at=NOW - dt.timedelta(minutes=3)),
])
def test_run_now_refuses_without_a_fresh_confirm(make):
    ws = FakeJobs()
    with pytest.raises(auth.RemoteNotAuthorized, match="Nothing was sent"):
        _authoring(ws).run_now("4711", make())
    assert ws.calls == []


def test_a_confirm_is_spent_by_one_call():
    ws = FakeJobs()
    jobs = _authoring(ws)
    once = _ok(ja.RUN_ENGINE)
    jobs.run_now(4711, once)
    with pytest.raises(auth.RemoteNotAuthorized, match="already used"):
        jobs.run_now(4711, once)
    assert len(ws.posts()) == 1


def test_create_refuses_a_bad_spec_before_the_confirm_and_sends_nothing():
    ws = FakeJobs()
    with pytest.raises(ja.JobSpecError, match="'run_as'"):
        _authoring(ws).create_job(_bad(run_as={}), _ok(ja.CREATE_ENGINE))
    assert ws.calls == []


# ---------------------------------------------------------------- sent once


def test_create_sends_one_post_with_repeatable_false(monkeypatch):
    seen = []
    real = ja.send_remote

    def spy(send, repeatable, *args, **kwargs):
        seen.append(repeatable)
        return real(send, repeatable, *args, **kwargs)
    monkeypatch.setattr(ja, "send_remote", spy)
    ws = FakeJobs()
    out = _authoring(ws).create_job(GOOD, _ok(ja.CREATE_ENGINE))
    assert out == {"ok": True, "host": HOST, "job_id": "4711", "name": "nightly sales", "paused": True,
                   "note": ja.PAUSED_NOTE}
    assert seen == [False]
    [call] = ws.calls
    assert (call["method"], call["path"], call["json"]) == ("POST", "/api/2.2/jobs/create", GOOD)
    assert call["auth"] == f"Bearer {TOKEN}"


def test_run_now_sends_one_post_with_repeatable_false_and_a_returned_idempotency_token(monkeypatch):
    seen = []
    real = ja.send_remote

    def spy(send, repeatable, *args, **kwargs):
        seen.append(repeatable)
        return real(send, repeatable, *args, **kwargs)
    monkeypatch.setattr(ja, "send_remote", spy)
    ws = FakeJobs()
    out = _authoring(ws).run_now("4711", _ok(ja.RUN_ENGINE), job_parameters={"day": "2026-11-23"})
    assert seen == [False]
    [call] = ws.calls
    assert call["path"] == "/api/2.2/jobs/run-now"
    token = call["json"]["idempotency_token"]
    assert len(token) == 36 and out["idempotency_token"] == token
    assert call["json"] == {"job_id": 4711, "idempotency_token": token, "job_parameters": {"day": "2026-11-23"}}
    assert out["run_id"] == "9001"


def test_run_now_reuses_the_idempotency_token_the_person_gives():
    ws = FakeJobs()
    out = _authoring(ws).run_now(4711, _ok(ja.RUN_ENGINE), idempotency_token="kept-token_1")
    assert ws.calls[0]["json"]["idempotency_token"] == "kept-token_1" == out["idempotency_token"]


@pytest.mark.parametrize("job_id, token, params", [("12a", "", None), (4711, "x" * 65, None), (4711, "a b", None),
                                                   (4711, "", {"bad name": "v"}), (4711, "", {"day": 1})])
def test_run_now_refuses_a_bad_id_token_or_parameter_and_sends_nothing(job_id, token, params):
    ws = FakeJobs()
    with pytest.raises(ValueError, match="Nothing was sent"):
        _authoring(ws).run_now(job_id, _ok(ja.RUN_ENGINE), idempotency_token=token, job_parameters=params)
    assert ws.calls == []


@pytest.mark.parametrize("answer", [Resp(500, {"message": "boom"}), Resp(502), Resp(503), Resp(504),
                                    requests.ReadTimeout("read timed out"), requests.ConnectionError("reset")])
def test_create_after_a_5xx_or_timeout_may_have_happened_and_is_not_sent_again(answer):
    ws = FakeJobs([answer])
    with pytest.raises(ja.JobsError) as err:
        _authoring(ws).create_job(GOOD, _ok(ja.CREATE_ENGINE))
    assert "may have been created" in str(err.value)
    assert "Check the Jobs list for 'nightly sales' before you try again." in str(err.value)
    assert err.value.maybe_done is True
    assert len(ws.posts()) == 1


@pytest.mark.parametrize("answer", [Resp(503), requests.ReadTimeout("read timed out"), Resp(200, {"nothing": 1})])
def test_run_now_after_a_5xx_or_timeout_may_have_started_and_keeps_the_token(answer):
    ws = FakeJobs([answer])
    with pytest.raises(ja.JobsError) as err:
        _authoring(ws).run_now(4711, _ok(ja.RUN_ENGINE))
    assert "may have started" in str(err.value) and "same idempotency token" in str(err.value)
    assert err.value.idempotency_token == ws.calls[0]["json"]["idempotency_token"]
    assert err.value.idempotency_token not in str(err.value)
    assert len(ws.posts()) == 1


def test_a_connection_that_never_opened_says_nothing_was_sent():
    ws = FakeJobs([requests.ConnectTimeout("connect timed out")])
    with pytest.raises(ja.JobsError, match="Nothing was sent") as err:
        _authoring(ws).create_job(GOOD, _ok(ja.CREATE_ENGINE))
    assert err.value.maybe_done is False


def test_a_429_was_refused_unread_so_send_remote_sends_it_once_more():
    ws = FakeJobs([Resp(429)])
    assert _authoring(ws).create_job(GOOD, _ok(ja.CREATE_ENGINE))["job_id"] == "4711"
    assert len(ws.posts()) == 2


def test_create_without_a_job_id_in_the_answer_may_have_happened():
    ws = FakeJobs([Resp(200, {})])
    with pytest.raises(ja.JobsError, match="may have been created"):
        _authoring(ws).create_job(GOOD, _ok(ja.CREATE_ENGINE))


# ---------------------------------------------------------------- refusals and tokens


@pytest.mark.parametrize("call", ["create", "run"])
def test_401_says_sign_in_again_and_drops_the_token_without_resending(call):
    ws = FakeJobs([Resp(401, {"message": f"bad token {TOKEN}"})])
    jobs = _authoring(ws, sign_in_again="Run databricks auth login again.")
    with pytest.raises(ja.JobsError) as err:
        jobs.create_job(GOOD, _ok(ja.CREATE_ENGINE)) if call == "create" else jobs.run_now(1, _ok(ja.RUN_ENGINE))
    text = str(err.value)
    assert text.startswith("Databricks refused the sign-in (HTTP 401). Run databricks auth login again.")
    assert "Nothing was created or started." in text
    assert err.value.status == 401 and err.value.maybe_done is False
    assert dba.was_refused(HOST, TOKEN)
    assert len(ws.posts()) == 1


@pytest.mark.parametrize("call, hint", [("create", "Ask a workspace admin to let you create jobs"),
                                        ("run", "Ask the job's owner for CAN MANAGE RUN on the job.")])
def test_403_gives_the_native_reason_and_who_to_ask(call, hint):
    ws = FakeJobs([Resp(403, {"error_code": "PERMISSION_DENIED", "message": f"User lacks permission. token={TOKEN}"})])
    jobs = _authoring(ws)
    with pytest.raises(ja.JobsError) as err:
        jobs.create_job(GOOD, _ok(ja.CREATE_ENGINE)) if call == "create" else jobs.run_now(1, _ok(ja.RUN_ENGINE))
    text = str(err.value)
    assert text.startswith("Databricks refused the request (HTTP 403). User lacks permission.")
    assert hint in text and TOKEN not in text
    assert len(ws.posts()) == 1


def test_no_message_ever_carries_the_token():
    answers = [Resp(401, {"message": TOKEN}), Resp(403, {"message": TOKEN}), Resp(400, {"message": f"Bearer {TOKEN}"}),
               Resp(500, {"message": TOKEN}), requests.ReadTimeout(TOKEN), requests.ConnectionError(TOKEN)]
    messages = []
    for answer in answers:
        dba._REFUSED.clear()
        for call in ("create", "run"):
            ws = FakeJobs([answer])
            jobs = _authoring(ws)
            with pytest.raises(ja.JobsError) as err:
                jobs.create_job(GOOD, _ok(ja.CREATE_ENGINE)) if call == "create" else jobs.run_now(1, _ok(ja.RUN_ENGINE))
            messages.append(str(err.value))
    assert messages and all(TOKEN not in m and "eyJ" not in m for m in messages), messages


def test_jobs_named_reads_the_jobs_list_with_a_get():
    ws = FakeJobs()
    rows = _authoring(ws).jobs_named("nightly sales")
    assert rows == [{"job_id": "4711", "name": "nightly sales", "created": "1"}]
    assert [(c["method"], c["path"], c["params"]["name"]) for c in ws.calls] == [("GET", "/api/2.2/jobs/list", "nightly sales")]


def test_reader_and_sender_must_be_for_one_workspace():
    from fabric_desktop.engines.databricks_sql import Client
    a = dba.TokenProvider(HOST, lambda: (TOKEN, None), "test")
    b = dba.TokenProvider("https://adb-1.1.azuredatabricks.net", lambda: (TOKEN, None), "test")
    with pytest.raises(ValueError, match="different workspaces"):
        ja.JobAuthoring(Client(a, FakeJobs()), ja.Sender(b, FakeJobs()))


# ---------------------------------------------------------------- created paused


_CRON = {"quartz_cron_expression": "0 0 2 * * ?", "timezone_id": "UTC"}
_PERIODIC = {"periodic": {"interval": 1, "unit": "DAYS"}}
_FILES = {"file_arrival": {"url": "abfss://landing@acct.dfs.core.windows.net/in/"}}


@pytest.mark.parametrize("key, block", [("schedule", _CRON | {"pause_status": "UNPAUSED"}),
                                        ("trigger", _PERIODIC | {"pause_status": "UNPAUSED"}),
                                        ("trigger", _FILES | {"pause_status": "UNPAUSED"}),
                                        ("continuous", {"pause_status": "UNPAUSED"})])
def test_a_block_that_would_start_runs_on_its_own_is_refused_and_nothing_is_sent(key, block):
    spec = _bad(schedule=None) | {key: block}
    out = ja.validate_job(spec)
    assert out["ok"] is False
    assert any(p.startswith(f"{key} pause_status is UNPAUSED, which would start runs on their own.")
               and "unpause the job in Databricks when it's ready" in p for p in out["problems"]), out["problems"]
    ws = FakeJobs()
    with pytest.raises(ja.JobSpecError, match="UNPAUSED"):
        _authoring(ws).create_job(spec, _ok(ja.CREATE_ENGINE))
    assert ws.calls == []


@pytest.mark.parametrize("key, block", [("schedule", _CRON), ("trigger", _PERIODIC), ("trigger", _FILES),
                                        ("continuous", {})])
def test_a_block_without_pause_status_is_sent_paused_and_the_note_says_so(key, block):
    spec = _bad(schedule=None) | {key: block}
    plan = ja.plan_create(spec)
    assert plan["body"][key]["pause_status"] == "PAUSED" and plan["note"] == ja.PAUSED_NOTE
    assert "pause_status" not in spec[key]          # the person's spec isn't changed
    ws = FakeJobs()
    out = _authoring(ws).create_job(spec, _ok(ja.CREATE_ENGINE))
    assert ws.posts()[0]["json"][key] == block | {"pause_status": "PAUSED"}
    assert out["paused"] is True
    assert out["note"] == ("The job is created paused, so nothing runs on its own. Unpause it in Databricks when "
                           "it's ready, and each run then bills DBUs.")


def test_a_job_with_no_schedule_says_it_runs_only_when_started():
    spec = _bad(schedule=None)
    assert ja.validate_job(spec)["scheduled"] is False
    out = _authoring(FakeJobs()).create_job(spec, _ok(ja.CREATE_ENGINE))
    assert out["paused"] is False and "only when started" in out["note"]


@pytest.mark.parametrize("change, words", [
    ({"trigger": _PERIODIC | {"pause_status": "PAUSED"}}, "only one of schedule, trigger or continuous"),
    ({"schedule": None, "trigger": {"pause_status": "PAUSED"}}, "exactly one of periodic or file_arrival"),
    ({"schedule": None, "trigger": {"periodic": {"interval": 1, "unit": "MINUTES"}}}, "HOURS, DAYS, WEEKS"),
    ({"schedule": None, "trigger": {"table_update": {"table_names": ["a.b.c"]}}}, "'table_update'"),
    ({"schedule": None, "continuous": {"pause_status": "PAUSED", "task_retry_mode": "NEVER"}}, "'task_retry_mode'"),
    ({"schedule": None, "continuous": {"pause_status": "STOPPED"}}, "must be PAUSED, or left out"),
])
def test_trigger_and_continuous_are_checked_strictly(change, words):
    out = ja.validate_job(_bad(**change))
    assert out["ok"] is False and any(words in p for p in out["problems"]), out["problems"]


def _with_repo(repo):
    spec = copy.deepcopy(GOOD)
    spec["tasks"][4]["libraries"] = [{"pypi": {"package": "pyyaml", "repo": repo}}]
    return spec


def test_a_pypi_repo_must_be_an_https_address():
    assert ja.problems(_with_repo("https://pypi.contoso.com/simple")) == []
    for repo in ("http://pypi.contoso.com/simple", "file:///etc", "", 7, {"a": "b"}, "https://x\n", "x" * 2001):
        found = ja.problems(_with_repo(repo))
        assert any("pypi repo" in p for p in found), repo


def test_a_deeply_nested_pypi_repo_is_refused_without_a_crash():
    deep: dict = {}
    for _ in range(100_000):
        deep = {"x": deep}
    spec = _with_repo(deep)
    assert any("pypi repo" in p for p in ja.problems(spec))
    plan = ja.plan_create(spec)
    assert not plan["ok"] and not plan["sent"]


def test_a_spec_over_the_size_cap_is_refused_and_one_under_it_is_not(monkeypatch):
    monkeypatch.setattr(ja, "MAX_BODY", len(json.dumps(GOOD)))
    assert ja.problems(GOOD) == []
    spec = copy.deepcopy(GOOD)
    spec["name"] += "x"
    assert any("larger than" in p for p in ja.problems(spec))
