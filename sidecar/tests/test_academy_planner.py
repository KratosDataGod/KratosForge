"""ACP-05: the study planner. Same inputs give the same plan; shown objectives and passed exercises are
skipped; heavier, weaker objectives come first and are interleaved; prerequisites come first; a plan that
can't fit says so and how many hours would; real DP-700 readiness plans without error."""

from __future__ import annotations

import datetime as dt

import pytest

from fabric_desktop import progress
from fabric_desktop.academy import exercises, planner, readiness


def _obj(oid, domain, state="not_started", answered=0, correct=0.0, passed=()):
    return {"id": oid, "domain": domain, "state": state,
            "measures": {"knowledge": {"correct": correct, "answered": answered}, "guided": list(passed),
                         "independent": [], "troubleshooting": [], "platform_verified": [], "retention": []}}


def _ready(objs):
    return {"certification": "dp-700",
            "domains": [{"id": "1", "weight": {"min": 10, "max": 10}}, {"id": "2", "weight": {"min": 50, "max": 50}}],
            "objectives": objs}


ACTS = [
    {"id": "E01", "title": "a", "objectives": ["1.1.1"], "mode": "challenge", "minutes": 30},
    {"id": "E02", "title": "b", "objectives": ["1.1.1"], "mode": "guided", "minutes": 30},
    {"id": "E10", "title": "c", "objectives": ["2.1.1"], "mode": "challenge", "minutes": 30, "prerequisites": ["E11"]},
    {"id": "E11", "title": "d", "objectives": ["2.1.1"], "mode": "troubleshoot", "minutes": 30},
    {"id": "E12", "title": "e", "objectives": ["2.1.2"], "mode": "guided", "minutes": 30},
    {"id": "E20", "title": "f", "objectives": ["2.1.3"], "mode": "guided", "minutes": 30},
]


def _ids(p):
    return [i.get("exercise", i["kind"]) for w in p["weeks"] for i in w["items"]]


def test_heavier_domains_first_interleaved_and_prerequisites_before():
    r = _ready([_obj("1.1.1", "1"), _obj("2.1.1", "2"), _obj("2.1.2", "2")])
    p = planner.plan(r, ACTS, today="2026-12-07", hours_per_week=10, template="14")
    assert p["fits"] and p["days"] == 14 and len(p["weeks"]) == 2
    assert _ids(p) == ["E11", "E12", "E02", "E10", "E01", "practice_exam"]
    assert p["weeks"][0]["start"] == "2026-12-07" and p["weeks"][1]["end"] == "2026-12-20"
    assert p["weeks"][0]["minutes"] == 510 and p["weeks"][0]["review_minutes"] == 90


def test_shown_objectives_and_passed_exercises_are_skipped():
    r = _ready([_obj("1.1.1", "1", passed=["dp-700/E02"]), _obj("2.1.1", "2", "shown"), _obj("2.1.2", "2")])
    p = planner.plan(r, ACTS, today="2026-12-07", hours_per_week=10, template="7")
    assert p["skipped_shown"] == ["2.1.1"]
    assert "E02" not in _ids(p) and "E10" not in _ids(p)


def test_weak_and_practised_change_priority():
    r = _ready([_obj("2.1.2", "2", "practised"), _obj("2.1.3", "2")])
    assert _ids(planner.plan(r, ACTS, today="2026-12-07", hours_per_week=1, template="self_paced"))[:2] == ["E20", "E12"]
    p = planner.plan(r, ACTS, today="2026-12-07", hours_per_week=1, template="self_paced", weak=["dp-700:2.1.2"])
    assert _ids(p)[:2] == ["E12", "E20"]
    low = _ready([_obj("2.1.2", "2", "practised", answered=4, correct=1.0), _obj("2.1.3", "2")])
    assert _ids(planner.plan(low, ACTS, today="2026-12-07", hours_per_week=1, template="self_paced"))[:2] == ["E12", "E20"]


def test_a_plan_that_doesnt_fit_says_so_and_what_would():
    r = _ready([_obj("1.1.1", "1"), _obj("2.1.1", "2"), _obj("2.1.2", "2")])
    p = planner.plan(r, ACTS, today="2026-12-07", hours_per_week=1, target="2026-12-14")
    assert not p["fits"] and p["unplanned"]
    assert p["needed_minutes"] == 5 * 30 + planner.PRACTICE_EXAM_MINUTES
    again = planner.plan(r, ACTS, today="2026-12-07", hours_per_week=p["hours_per_week_to_fit"], target="2026-12-14")
    assert again["fits"]


def test_same_inputs_same_plan_and_self_paced_has_no_exam():
    r = _ready([_obj("1.1.1", "1"), _obj("2.1.1", "2")])
    a = planner.plan(r, ACTS, today="2026-12-07", hours_per_week=5, template="self_paced")
    assert a == planner.plan(r, ACTS, today="2026-12-07", hours_per_week=5, template="self_paced")
    assert a["self_paced"] and len(a["weeks"]) == planner.SELF_PACED_WEEKS and "practice_exam" not in _ids(a)


def test_uncovered_objectives_are_listed():
    r = _ready([_obj("2.9.9", "2")])
    assert planner.plan(r, ACTS, today="2026-12-07", hours_per_week=5, template="7")["uncovered"] == ["2.9.9"]


def test_an_exercise_longer_than_a_week_does_not_empty_the_rest():
    acts = [{"id": "E01", "objectives": ["2.1.1"], "mode": "guided", "minutes": 120},
            {"id": "E02", "objectives": ["2.1.1"], "mode": "guided", "minutes": 20},
            {"id": "E03", "objectives": ["2.1.1"], "mode": "guided", "minutes": 20}]
    r = _ready([_obj("2.1.1", "2")])
    p = planner.plan(r, sorted(acts, key=lambda a: a["id"]), today="2026-12-07", hours_per_week=1, template="30")
    assert _ids(p)[:2] == ["E02", "E03"]
    assert [(u["exercise"], u["reason"]) for u in p["unplanned"]] == [("E01", "longer_than_a_week")]
    again = planner.plan(r, acts, today="2026-12-07", hours_per_week=p["hours_per_week_to_fit"], template="30")
    assert again["fits"] and "E01" in _ids(again)


def test_weak_objectives_come_as_review_gives_them_or_as_strings():
    r = _ready([_obj("2.1.2", "2", "practised"), _obj("2.1.3", "2")])
    rows = [{"objective": "dp-700:2.1.2", "wrong": 2, "items": []}]
    a = planner.plan(r, ACTS, today="2026-12-07", hours_per_week=1, template="self_paced", weak=rows)
    b = planner.plan(r, ACTS, today="2026-12-07", hours_per_week=1, template="self_paced", weak=["dp-700:2.1.2"])
    assert _ids(a)[:2] == _ids(b)[:2] == ["E12", "E20"]


@pytest.mark.parametrize("kwargs, words", [
    ({"template": "21"}, "template is one of"),
    ({"template": "7", "target": "2027-01-01"}, "not both"),
    ({}, "not both"),
    ({"target": "2026-12-07"}, "must be after today"),
    ({"target": "soon"}, "YYYY-MM-DD"),
    ({"template": "7", "hours_per_week": 0}, "more than 0"),
    ({"template": "7", "hours_per_week": 200}, "at most"),
    ({"template": "7", "hours_per_week": True}, "more than 0"),
])
def test_bad_input_is_refused(kwargs, words):
    args = {"today": "2026-12-07", "hours_per_week": 5, **kwargs}
    with pytest.raises(ValueError, match=words):
        planner.plan(_ready([]), ACTS, **args)


def test_real_dp700_readiness_plans_for_thirty_days():
    r = readiness.readiness(progress.empty(), "dp-700")
    acts = exercises.exercises("dp-700", include_drafts=True)
    p = planner.plan(r, acts, today="2026-12-07", hours_per_week=8, template="30")
    assert len(p["weeks"]) == 5 and p["skipped_shown"] == []
    planned = [i for w in p["weeks"] for i in w["items"] if i["kind"] == "exercise"]
    assert planned and all(w["used"] <= w["minutes"] for w in p["weeks"])
    assert len({i["exercise"] for i in planned}) == len(planned)


@pytest.mark.parametrize(("hours", "days"), [(6, 49), (3, 30), (10, 21), (4, 90)])
def test_the_hours_it_suggests_really_fit_the_real_pack(hours, days):
    # Weeks fill in order, so the plain sum can fit while the weeks don't (6 h, 49 days needed 8 h, not 7.5).
    r = readiness.readiness(progress.empty(), "dp-700")
    acts = [e for e in exercises.exercises("dp-700") if e["status"] == "live"]
    target = (dt.date(2026, 12, 14) + dt.timedelta(days=days)).isoformat()
    p = planner.plan(r, acts, today="2026-12-14", hours_per_week=hours, target=target)
    if p["fits"]:
        return
    again = planner.plan(r, acts, today="2026-12-14", hours_per_week=p["hours_per_week_to_fit"], target=target)
    assert again["fits"]


def test_no_hours_are_offered_when_even_the_most_cant_fit():
    r = readiness.readiness(progress.empty(), "dp-700")
    acts = [e for e in exercises.exercises("dp-700") if e["status"] == "live"]
    p = planner.plan(r, acts, today="2026-12-14", hours_per_week=6, target="2026-12-15")
    assert not p["fits"] and p["hours_per_week_to_fit"] is None
