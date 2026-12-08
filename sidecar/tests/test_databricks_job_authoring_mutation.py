"""Kill tests for engines/databricks_job_authoring.py (mutation testing batch 630).

Each limit is checked at its edge, each refusal by its words, and each write's answer by what it returns.
Everything runs against the fake Jobs API of test_databricks_job_authoring; nothing is sent anywhere."""

from __future__ import annotations

import copy
import datetime as dt
import json
from typing import Any

import pytest

from fabric_desktop.engines import databricks_auth as dba
from fabric_desktop.engines import databricks_job_authoring as ja

from test_databricks_discovery import HOST, TOKEN, Resp
from test_databricks_job_authoring import GOOD, NOW, FakeJobs, _authoring, _ok


@pytest.fixture(autouse=True)
def _forget_refused():
    dba._REFUSED.clear()
    yield
    dba._REFUSED.clear()


def nb(key: str = "t", **extra: Any) -> dict[str, Any]:
    return {"task_key": key, "notebook_task": {"notebook_path": "/Shared/a"}} | extra


def spec(*tasks: dict[str, Any], **top: Any) -> dict[str, Any]:
    return {"name": "one", "tasks": list(tasks) or [nb()]} | top


def wheel(**body: Any) -> dict[str, Any]:
    return {"task_key": "w", "python_wheel_task": {"package_name": "p"} | body, "existing_cluster_id": "c-1"}


def cluster(key: str = "main", **new: Any) -> dict[str, Any]:
    base = {"spark_version": "16.4", "node_type_id": "n", "num_workers": 1}
    return {"job_cluster_key": key, "new_cluster": {k: v for k, v in (base | new).items() if v is not None}}


def env(key: str = "py", **spec_: Any) -> dict[str, Any]:
    return {"environment_key": key, "spec": {"environment_version": "2"} | spec_}


def found(s: Any) -> list[str]:
    return ja.problems(s)


def has(s: Any, words: str) -> bool:
    return any(words in p for p in found(s))


# ---------------------------------------------------------------- limits, each at its edge

def test_tasks_take_one_to_a_hundred():
    assert found(spec(*[nb(f"t{i}") for i in range(100)])) == []
    assert has(spec(*[nb(f"t{i}") for i in range(101)]), "The job needs a tasks list of 1 to 100 tasks.")


def test_environments_take_at_most_ten_and_must_be_a_list():
    assert found(spec(environments=[env(f"e{i}") for i in range(10)])) == []
    message = "environments must be a list of at most 10. Write it as [...]."
    assert found(spec(environments=[env(f"e{i}") for i in range(11)])) == [message]
    assert found(spec(environments={"py": env()})) == [message]


def test_a_job_name_takes_up_to_4096_characters():
    assert found(spec(name="n" * 4096)) == []
    assert found(spec(name="n" * 4097)) == ["The job's name must be text of 1 to 4096 characters on one line. Fill it in."]


def test_tags_take_up_to_25():
    assert found(spec(tags={f"k{i}": "v" for i in range(25)})) == []
    assert found(spec(tags={f"k{i}": "v" for i in range(26)})) == ["A job takes at most 25 tags. Remove some."]


def test_a_spec_of_exactly_the_size_cap_passes_and_one_byte_more_does_not():
    base = spec(tags={"pad": ""})
    pad = ja.MAX_BODY - len(json.dumps(base))
    at_cap = spec(tags={"pad": "x" * pad})
    assert len(json.dumps(at_cap)) == ja.MAX_BODY == 4_000_000 and found(at_cap) == []
    over = spec(tags={"pad": "x" * (pad + 1)})
    assert found(over) == [("The job spec is larger than 4 MB. Make it smaller, for example with fewer or shorter "
                           "parameters.")]


@pytest.mark.parametrize("make, limit, words", [
    (lambda v: spec(nb(description=v)), 1000, "Task t description must be text of 1 to 1000"),
    (lambda v: spec(wheel(package_name=v)), 200, "Task w python_wheel_task package_name must be text of 1 to 200"),
    (lambda v: spec(wheel(entry_point=v)), 200, "Task w python_wheel_task entry_point must be text of 1 to 200"),
    (lambda v: spec(nb(existing_cluster_id="c-1", libraries=[{"pypi": {"package": v}}])), 200,
     "Task t library 1 pypi package must be text of 1 to 200"),
    (lambda v: spec(nb(existing_cluster_id="c-1", libraries=[{"pypi": {"package": "p", "repo": "https://" + v[8:]}}])),
     2000, "Task t library 1 pypi repo must be text of 1 to 2000"),
    (lambda v: spec(job_clusters=[cluster(spark_version=v)]), 100, "Job cluster 1 spark_version must be text of 1 to 100"),
    (lambda v: spec(job_clusters=[cluster(node_type_id=v)]), 100, "Job cluster 1 node_type_id must be text of 1 to 100"),
    (lambda v: spec(job_clusters=[cluster(policy_id=v)]), 100, "Job cluster 1 policy_id must be text of 1 to 100"),
    (lambda v: spec(environments=[env(environment_version=v[:-1] + "2")]), 20,
     "Environment 1 environment_version must be text of 1 to 20"),
    (lambda v: spec(schedule={"quartz_cron_expression": "0 0 2 * * ? " + v[12:], "timezone_id": "UTC"}), 200,
     "schedule quartz_cron_expression must be text of 1 to 200"),
    (lambda v: spec(schedule={"quartz_cron_expression": "0 0 2 * * ?", "timezone_id": v}), 100,
     "schedule timezone_id must be text of 1 to 100"),
])
def test_text_fields_take_their_limit_and_no_more(make, limit, words):
    assert not has(make("x" * limit), words)
    assert has(make("x" * (limit + 1)), words)


@pytest.mark.parametrize("make, low, high, words", [
    (lambda v: spec(nb(timeout_seconds=v)), 0, 604_800, "Task t timeout_seconds must be a whole number from 0 to 604800"),
    (lambda v: spec(job_clusters=[cluster(num_workers=v)]), 0, 10_000,
     "Job cluster 1 num_workers must be a whole number from 0 to 10000"),
    (lambda v: spec(job_clusters=[cluster(num_workers=None, autoscale={"min_workers": v, "max_workers": 10_000})]),
     0, 10_000, "Job cluster 1 min_workers must be a whole number from 0 to 10000"),
    (lambda v: spec(job_clusters=[cluster(num_workers=None, autoscale={"min_workers": 0, "max_workers": v})]),
     1, 10_000, "Job cluster 1 max_workers must be a whole number from 1 to 10000"),
    (lambda v: spec(trigger={"periodic": {"interval": v, "unit": "HOURS"}}), 1, 10_000,
     "trigger periodic interval must be a whole number from 1 to 10000"),
    (lambda v: spec(trigger={"file_arrival": {"url": "s3://b/", "min_time_between_triggers_seconds": v}}), 0, 86_400,
     "trigger file_arrival min_time_between_triggers_seconds must be a whole number from 0 to 86400"),
    (lambda v: spec(trigger={"file_arrival": {"url": "s3://b/", "wait_after_last_change_seconds": v}}), 0, 86_400,
     "trigger file_arrival wait_after_last_change_seconds must be a whole number from 0 to 86400"),
    (lambda v: spec(max_concurrent_runs=v), 1, 1000, "max_concurrent_runs must be a whole number from 1 to 1000"),
])
def test_numbers_take_their_range_and_no_more(make, low, high, words):
    assert not has(make(low), words) and not has(make(high), words)
    assert has(make(low - 1), words) and has(make(high + 1), words)


def test_a_quartz_cron_takes_six_or_seven_fields():
    words = "needs 6 or 7 fields"
    assert not has(spec(schedule={"quartz_cron_expression": "0 0 2 * * ? 2027", "timezone_id": "UTC"}), words)
    assert has(spec(schedule={"quartz_cron_expression": "0 0 2 * * ? 2027 x", "timezone_id": "UTC"}), words)


def test_an_unknown_field_is_named_by_its_first_100_characters():
    key = "k" * 99 + "LM"
    assert found(spec(**{key: 1}))[0].startswith(f"The job has the field {key[:100]!r}, which")


# ---------------------------------------------------------------- shapes and labels

def test_a_text_list_must_be_a_list():
    assert has(spec(wheel(parameters="--fast")), "Task w python_wheel_task parameters must be a list of text values.")


def test_an_id_that_isnt_text_is_refused_not_a_crash():
    assert has(spec(nb(existing_cluster_id=5)), "Task t existing_cluster_id isn't an ID Databricks gives.")


def test_a_task_is_named_by_its_place_when_its_key_isnt_one():
    out = found(spec(nb("good"), nb("bad key!")))
    assert "Task 2 needs a task_key of 1 to 100 letters, digits, _ or -. Name the task." in out
    assert has(spec(nb("good", description="")), "Task good description must be text")


def test_parts_are_numbered_from_one():
    assert has(spec(nb(existing_cluster_id="c-1", libraries=[{"whl": ""}])), "Task t library 1 whl must be text")
    assert has(spec(job_clusters=[cluster(spark_version="")]), "Job cluster 1 spark_version must be text")
    assert has(spec(environments=[env(environment_version="")]), "Environment 1 environment_version must be text")


def test_job_clusters_and_environments_that_arent_lists_are_refused_not_a_crash():
    assert "job_clusters must be a list. Write it as [...]." in found(spec(nb(job_cluster_key="main"),
                                                                          job_clusters="main"))
    assert "environments must be a list of at most 10. Write it as [...]." in found(
        spec(wheel() | {"existing_cluster_id": None} | {"environment_key": "py"}, environments="py"))


def test_cluster_and_environment_keys_must_be_text_and_their_own():
    for value in (5, "bad key!"):
        assert has(spec(job_clusters=[cluster(value)]), "Job cluster 1 needs its own job_cluster_key")
        assert has(spec(environments=[env(value)]), "Environment 1 needs its own environment_key")
    assert has(spec(job_clusters=[cluster(), cluster()]), "Job cluster 2 needs its own job_cluster_key")
    assert has(spec(environments=[env(), env()]), "Environment 2 needs its own environment_key")


def test_nested_blocks_that_are_objects_are_checked_inside():
    sql = {"task_key": "s", "sql_task": {"warehouse_id": "wh-1", "query": {"query_id": "bad id!"}}}
    assert has(spec(sql), "Task s sql_task query query_id isn't an ID Databricks gives.")
    sql = {"task_key": "s", "sql_task": {"warehouse_id": "wh-1", "file": {"path": ""}}}
    assert has(spec(sql), "Task s sql_task file path must be text")
    assert has(spec(trigger={"file_arrival": {"url": ""}}), "trigger file_arrival url must be text")
    assert has(spec(job_clusters=[cluster(num_workers=None, autoscale={"min_workers": -1, "max_workers": 2})]),
               "Job cluster 1 min_workers must be a whole number")


def test_named_parameters_alone_are_fine():
    assert found(spec(wheel(named_parameters={"a": "b"}))) == []


def test_depends_on_loops_are_found_and_a_diamond_is_not_one():
    def t(key: str, *deps: str) -> dict[str, Any]:
        return nb(key, depends_on=[{"task_key": d} for d in deps])
    loop = "The tasks' depends_on lists go round in a circle."
    assert has(spec(t("a", "b"), t("b", "a")), loop)
    assert has(spec(t("a", "c"), t("b", "a"), t("c", "b")), loop)
    assert not has(spec(t("a"), t("b", "a"), t("c", "a"), t("d", "b", "c")), loop)
    assert not has(spec(t("d", "b", "c"), t("b", "a"), t("c", "a"), t("a")), loop)


def test_a_spec_error_counts_its_problems_only_when_there_are_several():
    assert str(ja.JobSpecError(["One."])) == "One. Fix the spec and validate it again. Nothing was sent."
    assert str(ja.JobSpecError(["One.", "Two."])) == ("One. There are 2 problems in all. Fix the spec and validate it "
                                                      "again. Nothing was sent.")


# ---------------------------------------------------------------- writes

def test_for_tokens_builds_one_for_the_tokens_workspace():
    tokens = dba.TokenProvider(HOST, lambda: (TOKEN, None), "test")
    jobs = ja.JobAuthoring.for_tokens(tokens, FakeJobs())
    assert isinstance(jobs, ja.JobAuthoring) and jobs.host == HOST


def test_a_post_waits_60_seconds_for_the_answer():
    seen: list[Any] = []

    class Timed(FakeJobs):
        def request(self, method, url, headers=None, timeout=None, json=None, params=None):
            seen.append(timeout)
            return super().request(method, url, headers=headers, timeout=timeout, json=json, params=params)

    _authoring(Timed()).create_job(GOOD, _ok(ja.CREATE_ENGINE))
    assert ja.TIMEOUT == 60 and seen == [60]


def test_a_confirm_is_good_for_120_seconds_and_says_two_minutes_after():
    _authoring(FakeJobs()).create_job(GOOD, _ok(ja.CREATE_ENGINE, at=NOW - dt.timedelta(seconds=120)))
    with pytest.raises(ja.RemoteNotAuthorized, match="The confirm for creating a job is more than 2 minutes old."):
        _authoring(FakeJobs()).create_job(GOOD, _ok(ja.CREATE_ENGINE, at=NOW - dt.timedelta(seconds=121)))


@pytest.mark.parametrize("status, call, hint", [
    (400, "create", "Fix the spec as Databricks says, validate it again, then create it."),
    (404, "create", "Check the workspace URL."),
    (400, "run", "Check the job ID and its parameters, then start it again."),
    (404, "run", "Check the job ID in the Jobs list. The job may have been deleted."),
    (409, "run", "Check the request in Databricks and try again."),
])
def test_each_refusal_gives_its_own_next_step(status, call, hint):
    jobs = _authoring(FakeJobs([Resp(status, {"message": "No."})]))
    with pytest.raises(ja.JobsError) as err:
        jobs.create_job(GOOD, _ok(ja.CREATE_ENGINE)) if call == "create" else jobs.run_now(1, _ok(ja.RUN_ENGINE))
    assert str(err.value) == f"Databricks refused the request (HTTP {status}). No. {hint} Nothing was created or started."
    assert err.value.status == status and err.value.maybe_done is False


def test_an_answer_that_isnt_an_object_may_have_happened():
    jobs = _authoring(FakeJobs([Resp(200, [1, 2])]))
    with pytest.raises(ja.JobsError, match=r"answered \(HTTP 200\) with something this version can't read") as err:
        jobs.create_job(GOOD, _ok(ja.CREATE_ENGINE))
    assert err.value.maybe_done is True and err.value.status == 200


@pytest.mark.parametrize("call", ["create", "run"])
def test_an_answer_without_an_id_is_a_200_that_may_have_happened(call):
    jobs = _authoring(FakeJobs([Resp(200, {})]))
    with pytest.raises(ja.JobsError, match="answered without a") as err:
        jobs.create_job(GOOD, _ok(ja.CREATE_ENGINE)) if call == "create" else jobs.run_now(1, _ok(ja.RUN_ENGINE))
    assert err.value.status == 200 and err.value.maybe_done is True


def test_a_started_run_says_ok():
    out = _authoring(FakeJobs()).run_now("4711", _ok(ja.RUN_ENGINE), idempotency_token="tok-1")
    assert out == {"ok": True, "host": HOST, "job_id": "4711", "run_id": "9001", "idempotency_token": "tok-1"}


def test_good_is_not_changed_by_these_tests():
    assert ja.problems(copy.deepcopy(GOOD)) == []
