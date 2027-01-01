"""Databricks Associate content (performance, pipelines and troubleshooting batch): every exercise's reference
passes and every planted wrong answer fails, run the way CI proves an exercise is real; the troubleshooting
labs start from their broken state; and the simulated labs say so."""

from __future__ import annotations

import copy
import json

import pytest

from fabric_desktop.academy import configlab, exercises

PACK = "dbx-de-associate"
RECORDED = ("E52", "E53", "E54")                       # duckdb_lab over recorded run history and Spark metrics
MODELS = ("E22", "E27", "E28", "E29", "E30", "E55", "E57", "E58")   # config_model
BATCH = RECORDED + MODELS
TROUBLESHOOT = {"E54": ".sql", "E57": ".json", "E58": ".json"}


def _grading(eid):
    return exercises.registry.ROOT / PACK / "grading" / eid


def test_the_batch_has_no_problems():
    assert [p for p in exercises.problems() if any(f" {e}:" in p for e in BATCH)] == []


@pytest.mark.parametrize("eid", BATCH)
def test_the_reference_passes_and_every_wrong_answer_fails(eid):
    result = exercises.self_test(PACK, eid)
    assert result["solution"]["passed"], result["solution"]
    assert len(result["wrong"]) >= 4
    for name, r in result["wrong"].items():
        assert not r["passed"], f"{eid} {name} passed"


@pytest.mark.parametrize("eid", BATCH)
def test_each_lab_is_labelled_simulated_with_docs_to_read(eid):
    ex = exercises.get(PACK, eid)
    assert ex["class"] == "simulated" and ex["status"] == "draft" and ex["version"] == 1
    assert ex["adapter"] == ("duckdb_lab" if eid in RECORDED else "config_model")
    assert "Fabric" not in ex["engine_label"] + " ".join(ex["verifies"])
    assert ex["remediation"] and all(r.startswith("https://docs.databricks.com/aws/en/") for r in ex["remediation"])
    assert len(ex["hints"]) >= 3 and ex["does_not_verify"]


@pytest.mark.parametrize("eid", RECORDED)
def test_the_recorded_labs_protect_their_recordings(eid):
    kinds = [c["kind"] for c in exercises.get(PACK, eid)["validation"]]
    assert kinds == ["result_matches", "unchanged"]


@pytest.mark.parametrize("eid,ext", TROUBLESHOOT.items())
def test_each_troubleshooting_lab_starts_broken(eid, ext):
    ex = exercises.get(PACK, eid)
    starter = exercises.file_text(PACK, eid, ex["starter"])
    assert ex["mode"] == "troubleshoot" and ex["fault"]["planted"]
    assert (_grading(eid) / f"wrong-unchanged{ext}").read_text(encoding="utf-8") == starter
    if ext == ".json":
        assert not configlab.grade(starter, ex)["passed"]


def test_the_skew_lab_hides_the_null_key_in_the_starter():
    starter = exercises.file_text(PACK, "E54", "skewed_key.sql")
    assert "WHERE customer_id IS NOT NULL" in starter and "avg(duration_s)" in starter
    assert "IS NOT NULL" not in (_grading("E54") / "solution.sql").read_text(encoding="utf-8")


def _passes(eid, change):
    doc = json.loads((_grading(eid) / "solution.json").read_text(encoding="utf-8"))
    alt = copy.deepcopy(doc)
    change(alt)
    return configlab.grade(json.dumps(alt), exercises.get(PACK, eid))["passed"]


def test_other_spellings_of_the_same_answer_pass():
    assert _passes("E22", lambda d: d["joins"]["orders_products"].update(hint="BROADCASTJOIN(p)"))
    assert _passes("E22", lambda d: d["joins"]["orders_products"].update(hint="MAPJOIN(p)"))
    assert _passes("E27", lambda d: d["spark"]["sql"]["shuffle"].update(partitions=3000))
    assert _passes("E27", lambda d: d["spark"]["sql"].update(autoBroadcastJoinThreshold=104857600))
    assert _passes("E55", lambda d: d["catalogs"]["main"].update(predictive_optimization="ENABLE"))
    assert _passes("E55", lambda d: d["tables"]["orders"].update(cluster_by=["customer_id", "order_date"]))
    assert _passes("E30", lambda d: d["expectations"].reverse())
    assert _passes("E58", lambda d: d["cells"].update({"2_to_driver": ""}))


def test_the_shuffle_lab_rejects_too_few_partitions_and_a_broadcast_of_customers():
    assert not _passes("E27", lambda d: d["spark"]["sql"]["shuffle"].update(partitions=2000))
    assert not _passes("E27", lambda d: d["spark"]["sql"].update(autoBroadcastJoinThreshold=-1))
