"""Databricks Associate labs (ingest, dedupe, Git folders, run history, Delta maintenance): every exercise's
reference passes and every planted wrong answer fails, run the way CI proves an exercise is real."""

from __future__ import annotations

import pytest

from fabric_desktop.academy import exercises

PACK = "dbx-de-associate"
LABS = ("E05", "E06", "E07", "E18", "E32", "E44", "E45", "E51", "E56")
# Exercises that read tables, so they can be checked on hidden data and by running them again.
TABLE_LABS = ("E05", "E06", "E07", "E18", "E32", "E51")
TROUBLESHOOT = {"E18": "wrong-unchanged.py", "E32": "wrong-unchanged.py", "E45": "wrong-unchanged.git"}


def test_the_labs_have_no_problems():
    assert [p for p in exercises.problems() if any(f" {eid}:" in p for eid in LABS)] == []


@pytest.mark.parametrize("eid", LABS)
def test_the_reference_passes_and_every_wrong_answer_fails(eid):
    result = exercises.self_test(PACK, eid)
    assert result["solution"]["passed"], result["solution"]
    assert len(result["wrong"]) >= 4
    for name, r in result["wrong"].items():
        assert not r["passed"], f"{eid} {name} passed"


@pytest.mark.parametrize("eid", TABLE_LABS)
def test_each_table_lab_checks_hidden_data_and_a_rerun(eid):
    kinds = {(c["kind"], c.get("data")) for c in exercises.get(PACK, eid)["validation"]}
    assert ("result_matches", "hidden") in kinds and ("idempotent", None) in kinds


@pytest.mark.parametrize("eid", sorted(TROUBLESHOOT))
def test_a_troubleshooting_lab_starts_from_the_broken_work(eid):
    ex = exercises.get(PACK, eid)
    starter = exercises.file_text(PACK, eid, ex["starter"])
    grading = exercises.registry.ROOT / PACK / "grading" / eid
    assert ex["mode"] == "troubleshoot" and ex["fault"]["planted"]
    assert (grading / TROUBLESHOOT[eid]).read_text(encoding="utf-8") == starter


@pytest.mark.parametrize("eid", LABS)
def test_each_lab_is_a_draft_that_says_what_it_does_not_prove(eid):
    ex = exercises.get(PACK, eid)
    assert ex["status"] == "draft" and ex["version"] == 1
    assert ex["does_not_verify"] and ex["hints"] and ex["remediation"]
    assert all(r.startswith("https://docs.databricks.com/") for r in ex["remediation"])
    text = " ".join([ex["engine_label"], *ex["verifies"]])
    assert "Fabric" not in text


def test_the_maintenance_lab_teaches_the_seven_day_default():
    ex = exercises.get(PACK, "E56")
    report = next(c for c in ex["validation"] if c["kind"] == "config_matches")
    assert {"path": "default_would_delete", "equals": 0} == {k: v for k, v in report["rules"][1].items() if k != "why"}
    assert "7 days" in " ".join(ex["does_not_verify"])
