"""Databricks Associate governance batch (E59 to E64, objectives 7.1 to 7.4): Unity Catalog tables, grants, row
filters, column masks and ABAC, modelled as a JSON Unity Catalog state (config_model, SIMULATED). Every reference
passes, every planted wrong answer fails, and the untouched starter fails too."""

from __future__ import annotations

import json
import random

import pytest

from fabric_desktop.academy import configlab, exercises

PACK = "dbx-de-associate"
BATCH = ("E59", "E60", "E61", "E62", "E63", "E64")
GRADING = exercises.registry.ROOT / PACK / "grading"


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
def test_the_starter_fails_and_is_simulated(eid):
    ex = exercises.get(PACK, eid)
    assert ex["adapter"] == "config_model" and ex["class"] == "simulated" and ex["status"] == "draft"
    assert not configlab.grade(exercises.file_text(PACK, eid, ex["starter"]), ex)["passed"]


@pytest.mark.parametrize("eid", BATCH)
def test_each_wrong_answer_fails_for_its_own_reason(eid):
    """No two planted mistakes trip the same first failing rule, so each one teaches something different."""
    result = exercises.self_test(PACK, eid)
    firsts = [next(x["detail"] for x in r["results"] if not x["passed"]) for r in result["wrong"].values()]
    assert len(set(firsts)) == len(firsts)


def test_the_troubleshooting_exercise_starts_from_the_broken_grants():
    ex = exercises.get(PACK, "E61")
    starter = exercises.file_text(PACK, "E61", ex["starter"])
    assert ex["mode"] == "troubleshoot" and ex["fault"]["planted"]
    assert (GRADING / "E61" / "wrong-unchanged.json").read_text(encoding="utf-8") == starter


@pytest.mark.parametrize("eid", ("E60", "E61", "E62", "E64"))
def test_the_order_of_grants_doesnt_matter(eid):
    ex = exercises.get(PACK, eid)
    doc = json.loads((GRADING / eid / "solution.json").read_text(encoding="utf-8"))
    random.Random(7).shuffle(doc["grants"])
    doc["grants"].reverse()
    assert all(configlab.validators.config_matches(doc, c["rules"])["passed"] for c in ex["validation"])


def test_the_lessons_carry_the_real_sql():
    want = {"E59": ("SET MANAGED", "LOCATION '", "UNDROP TABLE"), "E60": ("REVOKE ALL PRIVILEGES", "GRANT USE SCHEMA"),
            "E61": ("GRANT USE CATALOG",), "E62": ("READ FILES",), "E63": ("SET ROW FILTER", "SET MASK"),
            "E64": ("CREATE POLICY", "MATCH COLUMNS", "SET TAGS")}
    for eid, needles in want.items():
        lesson = exercises.file_text(PACK, eid, "lesson.md")
        assert all(n in lesson for n in needles), eid


def test_remediation_points_at_databricks_docs():
    for eid in BATCH:
        ex = exercises.get(PACK, eid)
        assert ex["remediation"] and all(r.startswith("https://docs.databricks.com/aws/en/") for r in ex["remediation"])
