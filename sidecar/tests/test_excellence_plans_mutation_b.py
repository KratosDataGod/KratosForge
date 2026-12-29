"""excellence/plans.py paths its first mutation run (batch 716, docs/quality/mutation/batch-716.md) found
untested: the caps by their numbers, the graph's skipped parts and their wording, a not-known radius in
full, the walk's order by name, the template depth and size limits, cleaned keys and kept numbers."""

from __future__ import annotations

from fabric_desktop.excellence import catalog, controls as ct, evidence as ev, findings as fx, plans

AT = "2026-11-18T02:00:00+00:00"
WS = "11111111-2222-3333-4444-555555555555"
REG = catalog.registry()


def fail_result(c: ct.Control, *, detail: dict | None = None) -> tuple[dict, dict]:
    subj = ev.subject("item", "it-1", "Orders", workspace_id=WS, item_type=c.item_types[0]) if c.scope == "item" \
        else ev.subject(c.scope, WS, "Orders")
    rec = ev.record(c.evidence_kinds[0], subj, source="GET /test", confidence="verified_configuration",
                    collected_at=AT, payload={"x": 1})
    o = ct._outcome(c, subj, {"outcome": "fail", "evidence_ids": [rec["id"]], "text": "Found on Orders.",
                              "detail": detail or {}}, "verified_configuration")
    f = fx.make(c, o, c.severity)
    return f, {"outcomes": [o], "evidence": [rec], "findings": [f], "fixture": False, "assessed_at": AT}


ITEM = REG.get("FEA-PERF-001")  # an item control with a specific plan


def plan(graph=None, **change):
    f, r = fail_result(ITEM)
    return plans.plan_for({**f, **change}, r, graph=graph)


def chain(n: int) -> dict:
    ids = ["it-1"] + [f"n{i:03d}" for i in range(n)]
    return {"nodes": [{"id": i, "name": f"node {i}"} for i in ids],
            "edges": [{"from": a, "to": b} for a, b in zip(ids, ids[1:], strict=False)], "complete": True}


# ---- the caps, by their numbers


def test_the_caps_are_256_50_20_and_1000_characters_or_items():
    long = "x" * 3000
    g = {"nodes": [{"id": "it-1"}, {"id": "d", "name": long}], "edges": [{"from": "it-1", "to": "d"}]}
    p = plan(graph=g, discovered=long, benefit=long, detail=None)
    assert len(p["blast_radius"]["listed"][0]["name"]) == 256
    assert len(p["affected_resources"]["discovered"]) == 1000
    assert len(p["expected_benefit"]) == 1000
    wide = chain(60)
    wide["edges"] = [{"from": "it-1", "to": n["id"]} for n in wide["nodes"][1:]]
    b = plan(graph=wide)["blast_radius"]
    assert b["count"] == 60 and b["shown"] == 50 and len(b["listed"]) == 50 and b["truncated"] is True
    f, r = fail_result(REG.get("FEA-REL-003"), detail={"inactive": [f"a{i:02d}" for i in range(30)]})
    assert plans.plan_for(f, r)["affected_resources"]["named_in_finding"] == [f"a{i:02d}" for i in range(20)]


def test_a_whole_list_is_not_truncated():
    b = plan(graph=chain(3))["blast_radius"]
    assert b["count"] == 3 == b["shown"] and b["truncated"] is False


# ---- what a finding's detail names


def test_named_objects_come_from_strings_dicts_and_lists_in_key_order():
    f, r = fail_result(REG.get("FEA-REL-003"), detail={"b": "second", "a": "first", "c": ["  ", "third"],
                                                        "d": {"cell": "x", "line": 3, "ok": True}, "n": 4})
    got = plans.plan_for(f, r)["affected_resources"]["named_in_finding"]
    assert got == ["first", "second", "third", "cell x, line 3"]


# ---- the graph: complete or not, and what was skipped


def test_a_complete_graph_with_nothing_skipped_is_complete():
    b = plan(graph=chain(2))["blast_radius"]
    assert b["complete"] is True and b["reason"] is None and b["known"] is True


def test_edges_of_the_wrong_kind_are_one_skipped_part():
    b = plan(graph={"nodes": [{"id": "it-1"}], "edges": 5, "complete": True})["blast_radius"]
    assert b["known"] is True and b["complete"] is False
    assert b["reason"] == "1 malformed part of the graph given was skipped, so there may be more than this."


def test_nodes_of_the_wrong_kind_are_one_skipped_part():
    b = plan(graph={"nodes": 5, "edges": [{"from": "it-1", "to": "a"}], "complete": True})["blast_radius"]
    assert b["known"] is True and b["count"] == 1 and b["complete"] is False
    assert b["reason"] == "1 malformed part of the graph given was skipped, so there may be more than this."


def test_a_bad_node_and_a_differing_duplicate_are_two_skipped_parts():
    g = {"nodes": [{"id": "it-1"}, "junk", {"id": "a", "name": "A"}, {"id": "a", "name": "B"}],
         "edges": [{"from": "it-1", "to": "a"}], "complete": True}
    b = plan(graph=g)["blast_radius"]
    assert b["reason"] == "2 malformed parts of the graph given were skipped, so there may be more than this."
    one = {"nodes": [{"id": "it-1"}, {"id": "a", "name": "A"}, {"id": "a", "name": "B"}],
           "edges": [{"from": "it-1", "to": "a"}], "complete": True}
    assert plan(graph=one)["blast_radius"]["reason"].startswith("1 malformed part of the graph given was skipped")
    junk = {"nodes": [{"id": "it-1"}, "junk"], "edges": [], "complete": True}
    assert plan(graph=junk)["blast_radius"]["reason"].startswith("1 malformed part of the graph given was skipped")


def test_a_not_known_radius_is_all_empty():
    p = plan()
    for part in (p["blast_radius"], p["dependencies"]):
        assert {k: v for k, v in part.items() if k != "reason"} == {
            "known": False, "listed": [], "count": None, "shown": 0, "truncated": False, "cycle": None,
            "complete": False, "source": None}


def test_a_duplicate_node_keeps_the_one_first_by_its_sorted_json():
    # by sorted keys the "A" node is first; with the keys in their own order the "Z" node would be
    g = {"nodes": [{"id": "it-1"}, {"id": "x", "name": "Z", "type": "B"}, {"id": "x", "type": "C", "name": "A"}],
         "edges": [{"from": "it-1", "to": "x"}]}
    assert plan(graph=g)["blast_radius"]["listed"][0]["name"] == "A"
    # and compared as ASCII-escaped JSON: "é" sorts before "z", where "é" itself would sort after it
    g2 = {"nodes": [{"id": "it-1"}, {"id": "x", "name": "z"}, {"id": "x", "name": "é"}],
          "edges": [{"from": "it-1", "to": "x"}]}
    assert plan(graph=g2)["blast_radius"]["listed"][0]["name"] == "é"


def test_nodes_at_one_depth_are_listed_by_name_then_id():
    g = {"nodes": [{"id": "it-1"}, {"id": "a", "name": "Zed"}, {"id": "b", "name": "Alpha"}, {"id": "c"}],
         "edges": [{"from": "it-1", "to": x} for x in ("a", "b", "c")]}
    assert [x["id"] for x in plan(graph=g)["blast_radius"]["listed"]] == ["b", "a", "c"]


# ---- outcomes on other resources


def test_another_resources_pass_doesnt_hide_this_ones_fail():
    f, r = fail_result(ITEM)
    o = r["outcomes"][0]
    other = {**o, "outcome": "pass", "subject": {**o["subject"], "id": "it-2"}}
    assert plans.plan_for(f, {**r, "outcomes": [o, other]}) is not None


# ---- the plan's own parts


def test_a_specific_plan_knows_its_permissions():
    assert plan()["permissions"]["known"] is True


def test_a_rule_not_in_the_catalog_takes_the_findings_own_solution():
    f, r = fail_result(ITEM)
    gone = {**f, "rule": "FEA-XYZ-001@1.0.0", "solution": "Do the thing."}
    r3 = {**r, "outcomes": [{**r["outcomes"][0], "control_id": "FEA-XYZ-001", "rule": "FEA-XYZ-001@1.0.0"}]}
    assert plans.plan_for(gone, r3)["proposed_change"]["summary"] == "Do the thing."


# ---- templates


def test_template_numbers_and_flags_are_kept_and_keys_cleaned():
    t = [{"kind": "sql", "hours": 168, "ratio": 0.5, "on": True, "none": None, "a\x00b": 1, 7: "seven"}]
    got = plan(templates=t)["proposed_change"]["templates"][0]
    assert got == {"kind": "sql", "hours": 168, "ratio": 0.5, "on": True, "none": None, "a b": 1, "7": "seven"}


def test_too_deep_says_false_for_a_shallow_value():
    assert plans._too_deep([1, {"a": 2}]) is False


def test_a_template_32_deep_is_kept_and_33_deep_dropped():
    def nest(n: int) -> list:
        v: object = "leaf"
        for _ in range(n):
            v = [v]
        return v  # type: ignore[return-value]

    assert plan(templates=nest(32))["proposed_change"]["templates"] == nest(32)  # the leaf is at depth 32
    assert "templates" not in plan(templates=nest(33))["proposed_change"]


def test_dicts_count_toward_the_depth():
    v: object = "leaf"
    for _ in range(40):
        v = {"k": v}
    assert "templates" not in plan(templates=[v])["proposed_change"]


def test_a_template_of_more_than_100000_values_is_dropped():
    # the list itself and its values are counted: 100,000 in all is kept, 100,001 is dropped
    assert len(plan(templates=[0] * 99_999)["proposed_change"]["templates"]) == 99_999
    assert "templates" not in plan(templates=[0] * 100_000)["proposed_change"]
