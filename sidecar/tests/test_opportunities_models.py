"""OE-023: performance findings from a semantic model's best practices check as opportunities."""

from __future__ import annotations

from test_opportunities import WS
from test_opportunities_service_mutation import make  # noqa: F401 - the fixture

from fabric_desktop import jsonfile, model_bpa
from fabric_desktop.opportunities import model, model_bridge

OTHER = "99999999-2222-3333-4444-555555555555"


def _row(sev="Warning", cat="Performance", rule="Avoid floating point data types", obj="Sales[Amount]"):
    return {"Severity": sev, "Rule Name": rule, "Category": cat, "Object Type": "Column", "Object Name": obj,
            "Description": "Use decimal.", "URL": "https://example.invalid/rule"}


M1, M2 = "aaaaaaaa-1111-4111-8111-000000000001", "aaaaaaaa-1111-4111-8111-000000000002"


def _check(*rows, ws=WS["id"], model_id=M1, name="SM_Gold"):
    return model_bpa.findings({"rows": list(rows), "finished_at": "2026-12-26T10:00:00+00:00"}) | {
        "request_id": "r1", "workspace_id": ws, "model_id": model_id, "model": name}


def test_performance_errors_and_warnings_become_one_opportunity_with_no_saving_claimed():
    (o,) = model_bridge.from_bpa([_check(_row(), _row("Error", rule="Remove auto date tables", obj="Model"),
                                         _row(cat="Formatting"), _row("Info"))])
    assert o["title"] == "SM_Gold has 2 performance findings from its best practices check"
    assert o["current"] == ("The last best practices check of SM_Gold found 2 performance rules broken at Error or "
                            "Warning, 1 of them at Error.")
    assert (o["rule"], o["category"], o["action"], o["confidence"], o["effort"]) == (
        "OE-MODEL-PERF", "inefficient_code", "optimize_in_place", "high", "medium")
    assert [e["detail"]["severity"] for e in o["evidence"]] == ["Error", "Warning"]
    assert o["evidence"][0]["source"].endswith("on 2026-12-26T10:00:00+00:00")
    assert o["artifacts"][0] | {} == {"workspace_id": WS["id"], "item_id": M1, "type": "SemanticModel",
                                      "name": "SM_Gold", "role": "change"}
    assert o["affects"] == [] and o["impact"]["basis"] == "model" and model.problems(o) == []


def test_no_performance_finding_or_a_check_without_ids_gives_nothing():
    assert model_bridge.from_bpa([_check(_row(cat="Formatting"), _row("Info"))]) == []
    no_id = _check(_row())
    no_id.pop("model_id")
    assert model_bridge.from_bpa([no_id, "junk", {"model_id": "m", "findings": "x"}]) == []
    assert model_bridge.from_bpa(None) == []


def test_past_ten_findings_the_rest_are_counted():
    (o,) = model_bridge.from_bpa([_check(*[_row(obj=f"T[c{i}]") for i in range(11)])])
    assert o["evidence"][-1]["text"] == "1 more finding wasn't listed, because only the first 10 are."
    (o,) = model_bridge.from_bpa([_check(_row())])
    assert o["effort"] == "low" and o["current"].endswith("found 1 performance rule broken at Error or Warning.")


def test_the_assessment_reads_checks_kept_for_models_in_its_workspaces(make):  # noqa: F811
    s = make(items=[])
    s._bpa_dir.mkdir(parents=True, exist_ok=True)
    jsonfile.write_json(s._bpa_dir / "a.json", _check(_row()))
    jsonfile.write_json(s._bpa_dir / "b.json", _check(_row(), ws=OTHER, model_id=M2, name="Other"))
    jsonfile.write_json(s._bpa_dir / "c.json", ["not a check"])
    (s._bpa_dir / "d.json").write_text("{torn")
    r = s.optimization_assess(workspace_id=WS["id"])
    got = [o for o in r["opportunities"] if o["rule"] == "OE-MODEL-PERF"]
    assert [o["artifacts"][0]["item_id"] for o in got] == [M1] and got[0]["counted"] is False
    assert r["coverage"]["models_checked"] == 1


def test_no_checks_kept_adds_nothing(make):  # noqa: F811
    r = make(items=[]).optimization_assess(workspace_id=WS["id"])
    assert [o for o in r["opportunities"] if o["rule"] == "OE-MODEL-PERF"] == []
    assert r["coverage"]["models_checked"] == 0


def test_ids_that_arent_fabric_ids_and_links_that_arent_https_are_left_out():
    assert model_bridge.from_bpa([_check(_row(), model_id="../../x?y=1")]) == []
    assert model_bridge.from_bpa([_check(_row(), ws="evil")]) == []
    bad = _row()
    bad["URL"] = "javascript:alert(1)"
    (o,) = model_bridge.from_bpa([_check(bad, _row())])
    assert o["evidence"][0]["detail"]["url"] is None and o["evidence"][1]["detail"]["url"].startswith("https://")


def test_rules_that_couldnt_check_every_object_are_named():
    (o,) = model_bridge.from_bpa([_check(_row()) | {"not_evaluated": ["a", "b"]}])
    assert o["evidence"][-1]["text"] == "2 rules couldn't check every object, so this list may be incomplete."


def test_a_check_kept_before_it_named_its_model_is_read_from_its_file_name(make):  # noqa: F811
    s = make(items=[])
    old = _check(_row())
    for k in ("workspace_id", "model_id", "model"):
        old.pop(k)
    jsonfile.write_json(s._bpa_file(WS["id"], M1), old)
    jsonfile.write_json(s._bpa_dir / "x.json", _check(_row()) | {"model_id": "not-a-guid"})
    r = s.optimization_assess(workspace_id=WS["id"])
    (o,) = [o for o in r["opportunities"] if o["rule"] == "OE-MODEL-PERF"]
    assert o["artifacts"][0]["item_id"] == M1 and o["artifacts"][0]["name"] == "Model aaaaaaaa"
    assert r["coverage"]["models_checked"] == 1  # the one with a bad id isn't counted


def test_text_from_the_results_file_is_capped():
    (o,) = model_bridge.from_bpa([_check(_row(rule="R" * 2000, obj="O" * 2000))])
    assert len(o["evidence"][0]["detail"]["rule"]) == 500 and len(o["evidence"][0]["text"]) < 1600
