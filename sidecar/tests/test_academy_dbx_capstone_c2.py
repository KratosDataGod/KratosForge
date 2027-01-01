"""Databricks Associate capstone C2, a production data pipeline: the reference bundle passes every stage, each
planted wrong answer fails exactly the stage it is about, and other orderings and spellings of the same answer
still pass."""

from __future__ import annotations

import copy
import json

import pytest

from fabric_desktop.academy import configlab, exercises, registry

PACK = "dbx-de-associate"
GRADING = registry.ROOT / PACK / "grading" / "C2"
# Each wrong answer and the one stage (1-based check number) it must fail.
WRONG_STAGE = {
    "wrong-catalog-typed-into-job.json": 1,
    "wrong-silver-skips-ingest.json": 2,
    "wrong-loop-typed-regions.json": 3,
    "wrong-retry-at-once.json": 4,
    "wrong-no-timeout.json": 4,
    "wrong-publish-on-both-branches.json": 5,
    "wrong-crontab-schedule.json": 6,
    "wrong-pipeline-writes-dev.json": 7,
    "wrong-prod-runs-as-a-person.json": 8,
    "wrong-repair-reloads-bronze.json": 9,
    "wrong-baseline-includes-latest.json": 10,
    "wrong-average-baseline.json": 10,
    "wrong-canceled-counted-as-finished.json": 11,
    "wrong-blames-upstream-failed.json": 11,
}


def _solution() -> dict:
    return json.loads((GRADING / "solution.json").read_text(encoding="utf-8"))


def _failed(doc: dict) -> list[int]:
    result = configlab.grade(json.dumps(doc), exercises.get(PACK, "C2"))
    return [n for n, r in enumerate(result["results"], 1) if not r["passed"]]


def test_the_pack_has_no_problems():
    assert [p for p in exercises.problems() if p.startswith(PACK)] == []


def test_the_capstone_is_a_simulated_draft_on_its_objectives():
    ex = exercises.get(PACK, "C2")
    assert ex["status"] == "draft" and ex["version"] == 1 and ex["class"] == "simulated"
    assert ex["adapter"] == "config_model" and 1 <= ex["minutes"] <= 240
    assert ex["objectives"] == ["4.1", "4.2", "4.3", "5.2", "5.3", "6.1", "6.2"]
    objs = {o["id"]: o for o in registry.objectives(registry.certification(PACK))}
    assert all("C2" in objs[o]["capstones"] for o in ex["objectives"])
    assert len(ex["validation"]) == 11 and all(c["kind"] == "config_matches" for c in ex["validation"])
    assert all(c["pass"].startswith(f"Stage {n},") and c["fail"].startswith(f"Stage {n},")
               for n, c in enumerate(ex["validation"], 1))


def test_the_reference_passes_and_every_wrong_answer_fails():
    result = exercises.self_test(PACK, "C2")
    assert result["solution"]["passed"], result["solution"]
    assert set(result["wrong"]) == {*WRONG_STAGE, "wrong-unchanged.json"}
    for name, r in result["wrong"].items():
        assert not r["passed"], f"C2 {name} passed"


@pytest.mark.parametrize("name,stage", sorted(WRONG_STAGE.items()))
def test_each_wrong_answer_fails_only_its_own_stage(name, stage):
    doc = json.loads((GRADING / name).read_text(encoding="utf-8"))
    assert _failed(doc) == [stage]


def test_the_wrong_answers_cover_at_least_six_distinct_stages():
    assert len(set(WRONG_STAGE.values())) >= 6


def test_the_starter_fails_every_stage_and_wrong_unchanged_is_the_starter():
    starter = exercises.file_text(PACK, "C2", "bundle.json")
    assert (GRADING / "wrong-unchanged.json").read_text(encoding="utf-8") == starter
    assert _failed(json.loads(starter)) == list(range(1, 12))


def test_other_orderings_and_spellings_of_the_answer_pass():
    doc = _solution()
    alt = copy.deepcopy(doc)
    job = alt["resources"]["jobs"]["orders_daily"]
    job["tasks"].reverse()                                     # tasks in any order
    job["parameters"].reverse()                                # parameters in any order
    job["tasks"] = [dict(reversed(list(t.items()))) for t in job["tasks"]]   # keys in any order
    for t in job["tasks"]:
        if "for_each_task" in t:
            t["for_each_task"] = dict(reversed(list(t["for_each_task"].items())))
    job["description"] = "Daily orders load and report"       # an extra field the needs don't mention
    job["schedule"]["quartz_cron_expression"] = "0 0 5 ? * *"  # the other Quartz spelling
    alt["repair"]["rerun_tasks"] = ["publish_report", "check_publish", "build_gold", "build_silver"]
    alt["runbook"]["failure_rate_pct"] = 18.18                 # 2 of 11, unrounded
    alt = json.loads(json.dumps(dict(reversed(list(alt.items())))))
    assert _failed(alt) == []


def test_the_run_history_gives_the_runbook_answers():
    """The runbook's expected numbers follow from the recorded history, worked out here independently."""
    from statistics import median
    doc = _solution()
    runs = doc["run_history"]["runs"]
    ok = [r for r in runs if r["run_status"] == "Succeeded"]
    latest, before = ok[-1], ok[-8:-1]
    ratios = {k: latest["task_seconds"][k] / median(r["task_seconds"][k] for r in before) for k in latest["task_seconds"]}
    assert [k for k, v in ratios.items() if v > 1.5] == ["build_silver"]
    assert latest["task_seconds"]["build_silver"] == doc["runbook"]["latest_seconds"]
    assert median(r["task_seconds"]["build_silver"] for r in before) == doc["runbook"]["baseline_seconds"]
    finished = [r for r in runs if r["run_status"] != "Canceled"]
    failed = [r for r in finished if r["run_status"] in ("Failed", "Timed Out")]
    assert round(100 * len(failed) / len(finished), 1) == doc["runbook"]["failure_rate_pct"]
    incident = next(r for r in runs if r["run_id"] == doc["repair"]["run_id"])
    root = [k for k, s in incident["task_status"].items() if s in ("Failed", "Timed Out")]
    assert root == [doc["runbook"]["incident_root_task"]]
    assert sorted(k for k in incident["task_status"]) == sorted(doc["repair"]["rerun_tasks"])
