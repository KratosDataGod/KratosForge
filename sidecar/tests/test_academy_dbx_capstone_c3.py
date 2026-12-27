"""Databricks Associate capstone C3 (governed enterprise data platform): the reference passes, every planted
wrong answer fails the stage it was planted in, the access matrix covers every principal and table both ways,
and the CI access tests must catch the grant change planted in the starter."""

from __future__ import annotations

import json

import pytest

from fabric_desktop.academy import configlab, exercises

PACK = "dbx-de-associate"
GRADING = exercises.registry.ROOT / PACK / "grading" / "C3"
STAGES = ("layout", "tables", "grants", "matrix", "rows and masks", "abac", "ci workflow", "ci access tests")
# The stage (index into validation) each planted wrong answer must fail.
WRONG_STAGE = {
    "wrong-managed-location-on-one-schema": 0,
    "wrong-bank-feed-managed": 1,
    "wrong-engineers-no-create-external-table": 2,
    "wrong-regression-kept": 3,
    "wrong-analysts-no-use-schema": 3,
    "wrong-analysts-see-card-numbers": 4,
    "wrong-filter-forgets-engineers": 4,
    "wrong-tax-id-untagged": 5,
    "wrong-card-number-tagged-pii": 5,
    "wrong-deploy-before-tests": 6,
    "wrong-personal-token": 6,
    "wrong-tests-only-allowed-paths": 7,
    "wrong-starter": 0,
}


def _ex():
    return exercises.get(PACK, "C3")


def _doc(name):
    return json.loads((GRADING / name).read_text(encoding="utf-8"))


def test_c3_has_no_problems():
    assert [p for p in exercises.problems() if " C3" in p] == []


def test_c3_is_a_simulated_capstone_on_its_objectives():
    ex = _ex()
    assert ex["class"] == "simulated" and ex["adapter"] == "config_model" and ex["status"] == "draft"
    assert ex["objectives"] == ["5.4", "7.1", "7.2", "7.3", "7.4"] and ex["minutes"] <= 240
    assert len(ex["validation"]) == len(STAGES)
    cert = exercises.registry.certification(PACK)
    for o in exercises.registry.objectives(cert):
        if o["id"] in ex["objectives"]:
            assert "C3" in o.get("capstones", []), o["id"]


def test_the_reference_passes_and_each_wrong_answer_fails_its_own_stage():
    result = exercises.self_test(PACK, "C3")
    assert result["solution"]["passed"], result["solution"]
    assert {n.removesuffix(".json") for n in result["wrong"]} == set(WRONG_STAGE)
    for name, r in result["wrong"].items():
        stage = WRONG_STAGE[name.removesuffix(".json")]
        assert not r["passed"], name
        assert not r["results"][stage]["passed"], f"{name} should fail the {STAGES[stage]} stage"
    stages = {s for n, s in WRONG_STAGE.items() if n != "wrong-starter"}
    assert stages == set(range(len(STAGES)))   # every stage is caught by at least one planted mistake


def test_the_starter_fails_and_carries_the_planted_regression():
    ex = _ex()
    starter = exercises.file_text(PACK, "C3", ex["starter"])
    assert (GRADING / "wrong-starter.json").read_text(encoding="utf-8") == starter
    grants = json.loads(starter)["grants"]
    for priv in ("USE SCHEMA", "SELECT"):   # last week's GRANT USE SCHEMA, SELECT ON CATALOG finance
        assert {"on": "CATALOG", "securable": "finance", "principal": "emea_analysts", "privilege": priv} in grants
    assert not configlab.grade(starter, ex)["passed"]


def _readable(grants, principal, table):
    """Whether the grants let ``principal`` SELECT from ``table``: USE CATALOG, USE SCHEMA and SELECT on the
    table or a parent, as Unity Catalog's privilege inheritance works."""
    catalog, schema = table.split(".")[0], table.rsplit(".", 1)[0]
    mine = {(g["securable"], g["privilege"]) for g in grants if g["principal"] == principal}
    use_schema = (schema, "USE SCHEMA") in mine or (catalog, "USE SCHEMA") in mine
    select = any((s, p) in mine for s in (catalog, schema, table) for p in ("SELECT", "ALL PRIVILEGES"))
    return (catalog, "USE CATALOG") in mine and use_schema and select


def test_the_access_tests_are_the_matrix_the_reference_grants_give():
    doc = _doc("solution.json")
    tests = doc["ci"]["access_tests"]
    principals = list(doc["principals"])
    tables = [t["full_name"] for t in doc["tables"].values()]
    assert len(tests) == len(principals) * len(tables) == 20
    for t in tests:
        assert (t["expect"] == "allowed") == _readable(doc["grants"], t["principal"], t["table"]), t
    assert sum(t["expect"] == "denied" for t in tests) == 11


def test_the_access_tests_catch_the_planted_regression():
    """Run the reference's access tests against the regressed grants: some case must fail, and only a
    denied case can catch it. The allowed-only suite passes the regression, which is why it's wrong."""
    regressed = _doc("wrong-regression-kept.json")["grants"]
    tests = _doc("solution.json")["ci"]["access_tests"]
    failing = [t for t in tests if (t["expect"] == "allowed") != _readable(regressed, t["principal"], t["table"])]
    assert failing and all(t["expect"] == "denied" for t in failing)
    allowed_only = _doc("wrong-tests-only-allowed-paths.json")["ci"]["access_tests"]
    assert all((t["expect"] == "allowed") == _readable(regressed, t["principal"], t["table"]) for t in allowed_only)


def test_the_matrix_stage_checks_every_principal_and_table_both_ways():
    rules = _ex()["validation"][3]["rules"]
    doc = _doc("solution.json")

    def has(test, **where):
        return any(r.get(test) is not None and r.get("where") == where for r in rules)

    for p in doc["principals"]:
        for t in (x["full_name"] for x in doc["tables"].values()):
            catalog, schema = t.split(".")[0], t.rsplit(".", 1)[0]
            if _readable(doc["grants"], p, t):   # the allowed path: each link of it is required
                assert has("count_min", on="CATALOG", securable=catalog, principal=p, privilege="USE CATALOG"), (p, t)
                assert has("count_min", on="SCHEMA", securable=schema, principal=p, privilege="USE SCHEMA"), (p, t)
                assert any(r.get("count_min") and r["where"].get("principal") == p and r["where"].get("privilege") == "SELECT"
                           and r["where"].get("securable") in (catalog, schema, t) for r in rules), (p, t)
            else:   # the denied path: no SELECT at any level above or on the table
                for sec in (catalog, schema, t):
                    assert any(r.get("count") == 0 and r["where"] == {"principal": p, "securable": sec, "privilege": "SELECT"}
                               for r in rules), (p, t, sec)
