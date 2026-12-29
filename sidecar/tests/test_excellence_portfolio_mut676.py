"""Mutation batch 676: capacity scores (excellence/portfolio.py). The size limits are exact, `relevant`
answers a bool for a capacity's own outcomes, profile numbers inside lists and flags are checked, an
advisory failure keeps its finding, a tie of time picks the later fingerprint, and the evidence's oldest
and newest times come from every snapshot used, with or without fingerprints."""

from __future__ import annotations

import math

import pytest

from fabric_desktop.excellence import assess, evidence as ev, portfolio
from tests.test_excellence_portfolio import CAP, registry, score, ws_snap


def test_the_size_limits_are_500_snapshots_and_1000_workspaces():
    assert (portfolio.MAX_SNAPSHOTS, portfolio.MAX_WORKSPACES) == (500, 1000)
    a = ws_snap("ws-a", {"a1": "merge"})
    got = score([a] * 500, ["ws-a"])  # exactly the limit is accepted
    assert got["evidence"]["workspaces_assessed"] == 1
    with pytest.raises(ValueError, match="at most 500 snapshots, got 501"):
        score([a] * 501, ["ws-a"])
    ids = [f"ws-{i}" for i in range(1000)]
    assert score([], ids)["evidence"]["workspaces_listed"] == 1000
    with pytest.raises(ValueError, match="at most 1000 workspaces on one capacity, got 1001"):
        score([], ids + ["ws-x"])


def test_relevant_is_true_for_the_capacitys_own_outcome_and_false_for_another():
    mine = {"subject": {"type": "capacity", "id": CAP}, "dimension": "security"}
    other = {"subject": {"type": "capacity", "id": "cap-2"}, "dimension": "capacity_finops"}
    assert portfolio.relevant(mine, CAP, set()) is True
    assert portfolio.relevant(other, CAP, {"ws-a"}) is False
    item = {"subject": {"type": "item", "id": "i", "workspace_id": "ws-a"}, "dimension": "performance"}
    assert portfolio.relevant(item, CAP, {"ws-a"}) is True
    assert portfolio.relevant(item, CAP, {"ws-b"}) is False


def _snap_with_profile(profile: dict) -> dict:
    s = ws_snap("ws-a", {"a1": "merge"})
    s["profile"] = profile
    return s


@pytest.mark.parametrize("profile", [{"strict": True}, {"weights": [1.0, 2.5]}, {"nested": {"w": [0.5, False]}}])
def test_flags_and_finite_numbers_in_lists_are_a_valid_profile(profile):
    assert "profile isn't an object of finite numbers" not in portfolio._problems(_snap_with_profile(profile))


@pytest.mark.parametrize("profile", [{"weights": [1.0, math.nan]}, {"nested": {"w": [math.inf]}}, {"x": math.nan}])
def test_a_non_finite_number_anywhere_in_the_profile_is_refused(profile):
    assert "profile isn't an object of finite numbers" in portfolio._problems(_snap_with_profile(profile))


def _inferred_snap(text: str) -> dict:
    w = ev.subject("workspace", "ws-a")
    nb = ev.subject("item", "a1", workspace_id="ws-a", item_type="Notebook")
    records = [ev.record("workspace.inventory", w, source="test", confidence="verified_configuration",
                         collected_at="2026-11-01T00:00:00+00:00",
                         payload={"items": [{"id": "a1", "type": "Notebook", "name": "a1"}]}),
               ev.record("notebook.code", nb, source="test", confidence="inferred",
                         collected_at="2026-11-01T00:00:00+00:00", payload={"text": text})]
    return assess.assess(records, registry(), scope={"workspaces": [{"id": "ws-a", "name": "A"}]},
                         assessed_at="2026-11-01T09:00:00+00:00")


def test_an_advisory_failure_keeps_the_snapshots_advisory_finding():
    s = _inferred_snap("overwrite")
    perf = next(o for o in s["outcomes"] if o["control_id"] == "FEA-PERF-001")
    assert perf["outcome"] == "not_evaluated" and perf["advisory"]["outcome"] == "fail"
    got = score([s], ["ws-a"])
    assert [(f["rule"].split("@")[0], f["advisory"]) for f in got["findings"]] == [("FEA-PERF-001", True)]
    assert score([_inferred_snap("merge")], ["ws-a"])["findings"] == []


def test_a_tie_of_time_picks_the_later_fingerprint_not_the_canonical_text():
    a, b = ws_snap("ws-a", {"a1": "overwrite"}), ws_snap("ws-a", {"a1": "merge"})
    a["fingerprint"], b["fingerprint"] = "fp-b", "fp-a"
    # the canonical text alone would pick b (its note sorts later), the fingerprint picks a
    a["a_note"], b["a_note"] = "a", "z"
    for order in ([a, b], [b, a]):
        got = score(order, ["ws-a"])
        assert next(o for o in got["outcomes"] if o["control_id"] == "FEA-PERF-001")["outcome"] == "fail"


def test_the_workspace_name_is_the_one_listed_for_that_workspace():
    s = ws_snap("ws-a", {"a1": "merge"})
    s["scope"]["workspaces"] = [{"id": "ws-z", "name": "Zed"}, {"id": "ws-a", "name": "Alpha"}]
    got = score([s], ["ws-a"])
    assert got["workspaces"] == [{"id": "ws-a", "name": "Alpha", "assessed_at": s["assessed_at"], "state": "assessed"}]


def test_oldest_and_newest_span_every_snapshot_used_without_fingerprints():
    a = ws_snap("ws-a", {"a1": "merge"}, "01", cap_state=None)
    b = ws_snap("ws-b", {"b1": "merge"}, "05", cap_state=None)
    c = ws_snap("ws-c", {"c1": "merge"}, "09", cap_state="Active")
    for s in (a, b, c):
        s.pop("fingerprint")
    got = score([a, b], ["ws-a", "ws-b"])
    assert (got["evidence"]["oldest"], got["evidence"]["newest"]) == ("2026-11-01T09:00:00+00:00",
                                                                      "2026-11-05T09:00:00+00:00")
    # the capacity's snapshot without a fingerprint counts too
    got = score([a, c], ["ws-a"])
    assert (got["evidence"]["oldest"], got["evidence"]["newest"]) == ("2026-11-01T09:00:00+00:00",
                                                                      "2026-11-09T09:00:00+00:00")


def test_oldest_and_newest_differ_with_fingerprints():
    a = ws_snap("ws-a", {"a1": "merge"}, "01", cap_state=None)
    b = ws_snap("ws-b", {"b1": "merge"}, "05")
    got = score([a, b], ["ws-a", "ws-b"])
    assert (got["evidence"]["oldest"], got["evidence"]["newest"]) == ("2026-11-01T09:00:00+00:00",
                                                                      "2026-11-05T09:00:00+00:00")


def test_only_this_capacitys_outcomes_are_taken_from_the_capacity_snapshot():
    s = ws_snap("ws-b", {"b1": "overwrite"}, cap_state="Paused")
    cap = next(o for o in s["outcomes"] if o["subject"]["type"] == "capacity")
    s["outcomes"].append({**cap, "subject": {**cap["subject"], "id": "cap-2"}})  # another capacity's
    got = score([s], [])
    assert {o["subject"]["id"] for o in got["outcomes"]} == {CAP}
    assert [o["control_id"] for o in got["outcomes"]] == ["FEA-CAP-001"]


def test_an_unassessed_workspace_gets_gaps_only_for_workspace_and_item_controls():
    got = score([], ["ws-a"])
    ws_gaps = sorted(o["control_id"] for o in got["outcomes"] if o["subject"]["id"] == "ws-a")
    assert ws_gaps == ["FEA-PERF-001"]  # not the capacity control, nor security (another dimension)
    got = score([], ["ws-a"], dimensions=("performance", "capacity_finops"))
    assert sorted(o["control_id"] for o in got["outcomes"] if o["subject"]["id"] == "ws-a") == ["FEA-PERF-001"]
