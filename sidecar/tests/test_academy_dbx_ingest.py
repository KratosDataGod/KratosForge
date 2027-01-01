"""Databricks Associate content (compute and ingestion batch): E03, E04 (compute choice and cost), E08, E09
(COPY INTO), E10 to E12 (Auto Loader) and E13 (Lakeflow Connect). Each is a SIMULATED config_model exercise:
its reference passes, every planted wrong answer fails, and the labels say honestly what was modelled."""

from __future__ import annotations

import copy
import json

import pytest

from fabric_desktop.academy import configlab, exercises

PACK = "dbx-de-associate"
BATCH = ("E03", "E04", "E08", "E09", "E10", "E11", "E12", "E13")
GRADING = exercises.registry.ROOT / PACK / "grading"


def _solution(eid):
    return json.loads((GRADING / eid / "solution.json").read_text(encoding="utf-8"))


def _passes(eid, doc):
    return configlab.grade(json.dumps(doc), exercises.get(PACK, eid))["passed"]


def test_the_batch_has_no_problems():
    assert [p for p in exercises.problems() if p.split(":")[0] in BATCH] == []


@pytest.mark.parametrize("eid", BATCH)
def test_the_reference_passes_and_every_wrong_answer_fails(eid):
    result = exercises.self_test(PACK, eid)
    assert result["solution"]["passed"], result["solution"]
    assert len(result["wrong"]) >= 4
    for name, r in result["wrong"].items():
        assert not r["passed"], f"{eid} {name} passed"


@pytest.mark.parametrize("eid", BATCH)
def test_each_exercise_is_a_simulated_draft_with_honest_labels(eid):
    ex = exercises.get(PACK, eid)
    assert (ex["class"], ex["adapter"], ex["status"], ex["version"]) == ("simulated", "config_model", "draft", 1)
    assert "on this PC" in ex["engine_label"] and ex["does_not_verify"] and len(ex["hints"]) >= 3
    said = " ".join([ex["engine_label"], *ex["verifies"]])
    assert "Fabric" not in said and "Purview" not in json.dumps(ex)
    assert ex["remediation"] and all(r.startswith("https://docs.databricks.com/aws/en/") for r in ex["remediation"])


@pytest.mark.parametrize("eid", BATCH)
def test_the_starter_fails(eid):
    ex = exercises.get(PACK, eid)
    assert not configlab.grade(exercises.file_text(PACK, eid, ex["starter"]), ex)["passed"]


def test_the_troubleshooting_exercise_starts_from_the_broken_stream():
    ex = exercises.get(PACK, "E12")
    starter = exercises.file_text(PACK, "E12", ex["starter"])
    assert ex["mode"] == "troubleshoot" and "failOnNewColumns" in starter
    assert json.loads((GRADING / "E12" / "wrong-unchanged.json").read_text(encoding="utf-8")) == json.loads(starter)


def test_other_correct_spellings_pass():
    e03 = _solution("E03")
    e03["workloads"]["r_forecasting"]["auto_termination_minutes"] = 60
    assert _passes("E03", e03)

    e08 = _solution("E08")
    e08["statement"]["pattern"] = "orders_*.csv"
    e08["statement"]["format_options"]["header"] = True
    e08["runs"][3]["files_loaded"].reverse()
    assert _passes("E08", e08)

    e09 = _solution("E09")
    for clause in ("format_options", "copy_options"):
        e09["statements"]["nightly"][clause]["mergeSchema"] = True
    assert _passes("E09", e09)

    e10 = _solution("E10")
    e10["read_stream"]["options"].reverse()
    e10["table_columns_after_run_1"].reverse()
    assert _passes("E10", e10)

    e04 = _solution("E04")
    e04["estimates"]["serverless"]["nightly_cost_usd"] = 10.50
    assert _passes("E04", e04)


def test_each_auto_loader_mode_is_taught_where_it_fits():
    doc = _solution("E11")
    modes = {name: next(o["value"] for o in f["options"] if o["option"] == "cloudFiles.schemaEvolutionMode")
             for name, f in doc["feeds"].items()}
    assert sorted(modes.values()) == ["addNewColumns", "failOnNewColumns", "none", "rescue"]


def test_a_new_checkpoint_is_not_a_fix():
    doc = copy.deepcopy(_solution("E12"))
    for o in doc["write_stream"]["options"]:
        if o["option"] == "checkpointLocation":
            o["value"] += "_v2"
    assert not _passes("E12", doc)
