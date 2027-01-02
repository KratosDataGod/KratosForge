"""Databricks Associate content, Lakeflow Jobs and bundle batch (E34-E40, E42, E43, E47): every exercise's reference
passes, every planted wrong answer fails, the troubleshooting starters are planted wrong answers, and an answer
written another correct way (tasks in another order, keys in another order) still passes."""

from __future__ import annotations

import copy
import json

import pytest

from fabric_desktop.academy import configlab, exercises

PACK = "dbx-de-associate"
BATCH = ("E34", "E35", "E36", "E37", "E38", "E39", "E40", "E42", "E43", "E47")


def _solution(eid):
    return json.loads((exercises.registry.ROOT / PACK / "grading" / eid / "solution.json").read_text(encoding="utf-8"))


def _passes(eid, doc):
    return configlab.grade(json.dumps(doc), exercises.get(PACK, eid))


def test_the_batch_has_no_problems():
    assert [p for p in exercises.problems() if any(f" {eid}" in p or f"/{eid}" in p for eid in BATCH)] == []


@pytest.mark.parametrize("eid", BATCH)
def test_the_reference_passes_and_every_wrong_answer_fails(eid):
    result = exercises.self_test(PACK, eid)
    assert result["solution"]["passed"], result["solution"]
    assert len(result["wrong"]) >= 4
    for name, r in result["wrong"].items():
        assert not r["passed"], f"{eid} {name} passed"


@pytest.mark.parametrize("eid", BATCH)
def test_each_exercise_is_a_simulated_draft_that_says_what_it_models(eid):
    ex = exercises.get(PACK, eid)
    assert (ex["class"], ex["adapter"], ex["status"], ex["version"]) == ("simulated", "config_model", "draft", 1)
    assert ex["verifies"] and ex["does_not_verify"] and len(ex["hints"]) >= 3
    assert all(r.startswith("https://docs.databricks.com/") for r in ex["remediation"])
    assert "Fabric" not in ex["engine_label"] + " ".join(ex["verifies"])


@pytest.mark.parametrize("eid", ("E42", "E43"))
def test_the_troubleshooting_starters_are_planted_wrong_answers(eid):
    ex = exercises.get(PACK, eid)
    starter = exercises.file_text(PACK, eid, ex["starter"])
    grading = exercises.registry.ROOT / PACK / "grading" / eid
    assert ex["mode"] == "troubleshoot" and not configlab.grade(starter, ex)["passed"]
    assert (grading / "wrong-unchanged.json").read_text(encoding="utf-8") == starter


@pytest.mark.parametrize("eid", ("E34", "E35", "E36", "E37", "E43"))
def test_tasks_in_another_order_with_keys_in_another_order_still_pass(eid):
    doc = _solution(eid)
    alt = copy.deepcopy(doc)
    alt["tasks"] = [dict(reversed(list(t.items()))) for t in reversed(doc["tasks"])] if eid != "E43" else \
        [dict(reversed(list(t.items()))) for t in doc["tasks"]]
    if eid == "E43":   # its depends_on lists may come in any order, and the tasks may come in any order but silver's
        silver = next(t for t in alt["tasks"] if t["task_key"] == "refresh_silver")
        silver["depends_on"] = list(reversed(silver["depends_on"]))
        alt["tasks"][3], alt["tasks"][4] = alt["tasks"][4], alt["tasks"][3]
    assert _passes(eid, alt)["passed"]


def test_the_jobs_exercises_accept_other_spellings_of_the_same_answer():
    e39 = _solution("E39")
    e39["schedule"]["quartz_cron_expression"] = "0 30 6 ? * 2-6"
    assert _passes("E39", e39)["passed"]
    e40 = _solution("E40")
    e40["jobs"]["gold_refresh"]["trigger"]["table_update"]["table_names"].reverse()
    e40["jobs"]["orders_ingest"]["trigger"]["file_arrival"]["url"] = "/Volumes/main/landing/orders/incoming"
    assert _passes("E40", e40)["passed"]
    e42 = _solution("E42")
    e42["repair"]["rerun_tasks"] = ["publish_report", "transform_orders", "build_gold"]
    e42["repair"]["rerun_dependent_tasks"] = True
    e42["job"]["tasks"][2]["timeout_seconds"] = 2700
    e42["job"]["tasks"][2]["depends_on"].reverse()
    assert _passes("E42", e42)["passed"]
    e38 = _solution("E38")
    loop = e38["tasks"][1]
    loop["for_each_task"] = dict(reversed(list(loop["for_each_task"].items())))
    assert _passes("E38", e38)["passed"]


def test_the_repair_never_reruns_a_task_that_succeeded():
    doc = _solution("E42")
    for done in ("ingest_orders", "ingest_customers"):
        bad = copy.deepcopy(doc)
        bad["repair"]["rerun_tasks"].append(done)
        assert not _passes("E42", bad)["passed"], done


def test_the_bundle_accepts_its_resources_written_in_another_order():
    doc = _solution("E47")
    job = doc["resources"]["jobs"]["nightly_orders"]
    job["tasks"].reverse()
    doc["resources"] = dict(reversed(list(doc["resources"].items())))
    pipe = doc["resources"]["pipelines"]["orders_silver"]
    doc["resources"]["pipelines"]["orders_silver"] = dict(reversed(list(pipe.items())))
    assert _passes("E47", doc)["passed"]
