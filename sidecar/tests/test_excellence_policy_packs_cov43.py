"""Policy packs (excellence/policy_packs.py): the checks the other tests leave. Each malformed part of a pack is
named, a pack that is too big or refers to itself is refused without recursion, a name that isn't valid text
can't be matched, and a diff counts a new scope or new weights as able to raise a score. Every pack, name and
id here is made up."""

from __future__ import annotations

import pytest

from fabric_desktop.excellence import policy_packs as pp

from tests.test_excellence_policy_packs import REG, full, pack, problems

WEIGHTS = full()["rules"]["weights"]


@pytest.mark.parametrize("mutate, needle", [
    (lambda p: p["rules"].update(naming={"workspace": {"pattern": 3}}), "rules.naming.workspace.pattern: a pattern is a non-empty string"),
    (lambda p: p["rules"].update(naming={"workspace": {"pattern": ""}}), "rules.naming.workspace.pattern: a pattern is a non-empty string"),
    (lambda p: p["rules"].update(naming={"workspace": {"color": "red"}}), "rules.naming.workspace: an object with pattern and/or max_length"),
    (lambda p: p["rules"].update(naming={"workspace": {"pattern": "^a$", "item_types": ["Notebook"]}}),
     "rules.naming.workspace: an object with pattern and/or max_length"),  # item types only for items
    (lambda p: p["rules"].update(naming={"item": "^a$"}), "rules.naming.item: an object with pattern and/or max_length (and item_types)"),
    (lambda p: p["rules"].update(naming={"item": {"pattern": "^a$", "item_types": "Notebook"}}),
     "rules.naming.item.item_types: a list of 1 to"),
    (lambda p: p["rules"].update(naming={"item": {"pattern": "^a$", "item_types": []}}), "rules.naming.item.item_types: a list of 1 to"),
    (lambda p: p["rules"].update(naming={"item": {"pattern": "^a$", "item_types": ["Notebook", ""]}}),
     "rules.naming.item.item_types: a list of 1 to"),
    (lambda p: p["rules"].update(naming={"item": {"pattern": "^a$", "item_types": ["Notebook", "Notebook"]}}),
     "rules.naming.item.item_types: lists something twice"),
    (lambda p: p.update(description="x" * 4001), "description: a string of at most 4000 characters"),
    (lambda p: p.update(created="2026-13-45"), "created: an ISO 8601 date"),
    (lambda p: p["rules"].update(severity_overrides=["FEA-SEC-001"]), "rules.severity_overrides: an object of control id to severity"),
    (lambda p: p["rules"].update(severity_overrides={"FEA-SEC-001": {"severity": "high", "why": "x"}}),
     "rules.severity_overrides.FEA-SEC-001: an object has only severity and reason"),
    (lambda p: p["rules"].update(disabled={"FEA-GOV-001": "wiki"}), "rules.disabled: a list of {control_id, reason}"),
    (lambda p: p["rules"].update(disabled=[{"control_id": "FEA-GOV-001", "reason": "wiki"},
                                           {"control_id": "FEA-GOV-001", "reason": "again"}]), "FEA-GOV-001 is disabled twice"),
    (lambda p: p["rules"].update(weights=[10] * 10), "rules.weights: an object of dimension to weight"),
    (lambda p: p["rules"].update(applicability=[]), "rules.applicability: an object of control id to {item_types, workspaces}"),
    (lambda p: p["rules"].update(disabled=[{"control_id": "FEA-SEC-003", "reason": "x"}],
                                 applicability={"FEA-SEC-003": {"workspaces": ["^prod-.*$"]}}),
     "rules.applicability.FEA-SEC-003: FEA-SEC-003 is disabled; scoping it too is ambiguous"),
])
def test_each_malformed_part_is_named(mutate, needle):
    p = pack()
    mutate(p)
    got = problems(p)
    assert any(needle in x for x in got), got


def test_a_pack_without_rules_says_so_and_its_other_fields_are_still_checked():
    p = pack()
    del p["rules"]
    assert problems(p) == ["missing rules"]
    p["version"] = "1"
    assert sorted(problems(p)) == ["missing rules", "version: like 1.0.0"]


def test_a_pack_too_big_or_that_refers_to_itself_is_refused_without_recursion(monkeypatch):
    big = pack(naming={"item": {"pattern": "^a$", "item_types": ["Notebook"]}})
    with monkeypatch.context() as m:
        m.setattr(pp, "MAX_VALUES", 5)
        assert problems(big) == ["the pack holds over 5 values; it is too big to check"]
    looped = pack()
    looped["rules"]["self"] = looped
    assert problems(looped) == ["the pack refers to itself"]


def test_a_name_or_pack_text_that_isnt_valid_text_is_refused():
    with pytest.raises(ValueError, match="isn't valid text"):
        pp.matches("^a$", "prod-\ud800")
    assert pp.matches("^prod-.*$", "prod-sales") is True
    with pytest.raises(pp.PolicyPackError, match="lone surrogate"):
        pp.loads('{"id": "\ud800"}', REG)


def test_a_new_scope_or_new_weights_can_raise_a_score():
    old = pack()
    new = pack(applicability={"FEA-DE-001": {"item_types": ["Notebook"]}}, weights=WEIGHTS)
    new["version"] = "1.1.0"
    got = pp.diff(old, new, REG)
    assert "rules.applicability.FEA-DE-001" in got["relaxes"]
    assert [r for r in got["relaxes"] if r.startswith("rules.weights.")] == [f"rules.weights.{d}" for d in sorted(WEIGHTS)]
    assert got["problems"] == []


def test_a_rule_that_isnt_an_object_is_compared_whole():
    old, new = pack(), pack()
    old["rules"]["disabled"] = "none"  # not a list: compared as one value
    new["rules"]["disabled"] = "all"
    new["version"] = "1.0.1"
    changes = pp.diff(old, new, REG)["changes"]
    assert {"path": "rules.disabled", "change": "changed", "old": "none", "new": "all"} in changes
