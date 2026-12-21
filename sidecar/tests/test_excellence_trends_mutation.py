"""Kill tests for excellence/trends.py (mutation testing batch 638).

Each test pins a limit, a refusal's words, a note's edges or a field the module's other tests left open.
Snapshots are copies of one real assess result with their time and scores set by hand."""

from __future__ import annotations

import copy
import math
from typing import Any

import pytest

from fabric_desktop.excellence import trends
from tests.test_excellence_trends import snap

BASE = snap("01")


def at(day: int, *, score: Any = 50.0, coverage: Any = 80.0, outcomes: list[dict[str, Any]] | None = None,
       **change: Any) -> dict[str, Any]:
    """BASE at 2026-11-<day> 09:00 UTC, its overall score and coverage set, with any top-level change."""
    s = copy.deepcopy(BASE)
    s["assessed_at"] = f"2026-11-{day:02}T09:00:00+00:00"
    s["scores"]["overall"].update(score=score, coverage=coverage)
    if outcomes is not None:
        s["outcomes"] = outcomes
    return s | change


def note_ids(step: dict[str, Any]) -> list[str]:
    return [n["id"] for n in step["notes"]]


# ---- input checks

def test_at_most_100_snapshots():
    many = [copy.deepcopy(BASE) for _ in range(101)]
    with pytest.raises(ValueError, match="at most 100 snapshots in one trend, got 101"):
        trends.trend(many)
    hundred = []
    for i in range(100):
        s = copy.deepcopy(BASE)
        s["assessed_at"] = f"2026-11-01T09:{i // 60:02}:{i % 60:02}+00:00"
        hundred.append(s)
    assert trends.trend(hundred)["count"] == 100


def test_a_time_without_a_zone_is_refused():
    with pytest.raises(ValueError, match="not a time with a zone: '2026-11-01T09:00:00'"):
        trends._at("2026-11-01T09:00:00")


def test_a_score_block_that_isnt_an_object_says_so():
    s = copy.deepcopy(BASE)
    s["scores"]["overall"] = [1]
    assert trends.problems(s) == ["scores.overall isn't an object"]


def test_dimension_problems_come_in_the_order_of_the_dimensions_names():
    s = copy.deepcopy(BASE)
    s["scores"]["dimensions"] = {"b": "x1", "a": "x2"}
    assert trends.problems(s) == ["scores.dimensions.a isn't an object", "scores.dimensions.b isn't an object"]


def test_a_rule_version_that_isnt_text_is_refused():
    s = copy.deepcopy(BASE)
    s["rule_versions"] = {"FEA-SEC-001": 1}
    assert trends.problems(s) == ["rule_versions isn't a map of control id to version"]


def test_a_repeated_outcome_names_its_control_and_resource():
    s = copy.deepcopy(BASE)
    s["outcomes"] = [*s["outcomes"], copy.deepcopy(s["outcomes"][0])]
    assert trends.problems(s) == ["outcome 3 repeats FEA-SEC-001 on ws-1"]


# ---- comparisons

def test_a_new_profile_version_alone_makes_snapshots_not_comparable():
    later = at(2)
    later["profile"] = later["profile"] | {"version": "9.9.9"}
    assert trends.comparability(at(1), later)["reasons"] == ["profile"]


def test_a_delta_of_zero_is_never_negative_zero():
    assert math.copysign(1.0, trends._delta(0.0, -0.0)) == 1.0


def test_a_dimension_scored_in_only_one_snapshot_has_deltas_and_one_in_neither_has_none():
    a, b = at(1), at(2)
    del a["scores"]["dimensions"]["security"]
    del a["scores"]["dimensions"]["governance"], b["scores"]["dimensions"]["governance"]
    dims = trends._deltas(a, b)["dimensions"]
    assert "security" in dims and "governance" not in dims
    assert dims["security"]["score"] == {"from": None, "to": 0.0, "delta": None}


# ---- the score-up, coverage-down note

@pytest.mark.parametrize("first, second, noted", [
    ((50.0, 80.0), (51.0, 79.0), True),
    ((50.0, 80.0), (50.0, 79.0), False),
    ((50.0, 80.0), (51.0, 80.0), False),
    ((None, 80.0), (51.0, 79.0), False),
])
def test_score_up_coverage_down_needs_both(first, second, noted):
    step = trends.trend([at(1, score=first[0], coverage=first[1]), at(2, score=second[0], coverage=second[1])])["steps"][0]
    assert ("score_up_coverage_down" in note_ids(step)) is noted


def test_a_score_that_moved_with_no_result_or_coverage_change_isnt_coverage_only():
    step = trends.trend([at(1, score=50.0), at(2, score=51.0)])["steps"][0]
    assert step["outcome_changes"] == 0 and step["coverage_changes"] == 0
    assert "coverage_only" not in note_ids(step)


# ---- transitions

def test_a_recurring_fail_is_verified_and_a_resource_gone_hasnt_changed_its_rule():
    first = at(1)
    gone = [o for o in first["outcomes"] if o["subject"]["id"] != "n2"]
    step = trends.trend([first, at(2, outcomes=gone)])["steps"][0]
    by = {(t["control_id"], t["subject"]["id"]): t for t in step["transitions"]}
    assert by[("FEA-DE-001", "n2")]["kind"] == "no_longer_assessed"
    assert by[("FEA-DE-001", "n2")]["rule_changed"] is False
    assert by[("FEA-SEC-001", "ws-1")]["kind"] == "recurring"
    assert by[("FEA-SEC-001", "ws-1")]["still_failing_unverified"] is False


# ---- the span

def test_the_span_runs_from_the_first_snapshot_to_the_last():
    two = trends.trend([at(1, score=10.0), at(2, score=20.0)])
    assert two["span"]["overall"]["score"] == {"from": 10.0, "to": 20.0, "delta": 10.0}
    three = trends.trend([at(1, score=10.0), at(2, score=20.0), at(3, score=40.0)])
    assert three["span"]["overall"]["score"] == {"from": 10.0, "to": 40.0, "delta": 30.0}
    assert trends.trend([at(1)])["span"] is None
