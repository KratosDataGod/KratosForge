"""academy/review.py paths its first mutation run (batch 723, docs/quality/mutation/batch-723.md) left
untested: the edges of the 30-day window, box 3 as the first solid box, the last answer (not the first) as
the one that counts, a due date of exactly today, a limit of 0, and an exam row's right or wrong answer."""

from __future__ import annotations

import pytest

from fabric_desktop.academy import review

Q = "dp-700/2.2.9-q1"
E = "dp-700/E37"
OBJ = "dp-700:2.2.9"


def _rec(state, item=Q, *, correct=True, confidence="sure", today="2026-12-01", kind="question", objective=OBJ):
    return review.record(state, item, kind=kind, objective=objective, correct=correct, confidence=confidence,
                         today=today)


def _objective(state, today):
    return review.summary(state, today)["objectives"][OBJ]


def test_an_answer_exactly_30_days_ago_no_longer_counts_against_knowledge():
    s = review.new_state()
    for d in ("2026-12-01", "2026-12-02", "2026-12-03"):
        s = _rec(s, today=d)
    assert not review.counts_for_knowledge(s, Q, "2026-12-30")    # 29 days after the first: all three count
    assert review.counts_for_knowledge(s, Q, "2026-12-31")        # exactly 30 days after: the first drops out


def test_a_wrong_answer_exactly_30_days_ago_no_longer_makes_an_objective_weak():
    s = _rec(review.new_state(), correct=False, today="2026-12-01")
    s = _rec(s, correct=False, today="2026-12-02")
    assert review.weak_objectives(s, "2026-12-30") == [{"objective": OBJ, "wrong": 2, "items": [Q]}]
    assert review.weak_objectives(s, "2026-12-31") == []


def test_box_three_is_already_solid_for_a_question_and_an_exercise():
    s = review.new_state()
    for d in ("2026-12-01", "2026-12-04"):
        s = _rec(s, today=d)
        s = _rec(s, E, kind="exercise", today=d)
    assert s["items"][Q]["box"] == 3 and s["items"][E]["box"] == 3
    assert _objective(s, "2026-12-04") == {"items": 2, "due": 0, "recognised": 1, "did_it": 1}


def test_a_question_and_an_exercise_are_scored_by_their_own_rule():
    # Each reaches box 3 sure, then is answered right but guessed: still box 3. An exercise passed again
    # counts as did it whatever the confidence; a question needs its last answer sure.
    question, exercise = review.new_state(), review.new_state()
    for d in ("2026-12-01", "2026-12-04", "2026-12-11"):
        sure = "sure" if d != "2026-12-11" else "guessed"
        question = _rec(question, confidence=sure, today=d)
        exercise = _rec(exercise, E, kind="exercise", confidence=sure, today=d)
    assert question["items"][Q]["box"] == 3 and exercise["items"][E]["box"] == 3
    assert _objective(question, "2026-12-11") == {"items": 1, "due": 0, "recognised": 0, "did_it": 0}
    assert _objective(exercise, "2026-12-11") == {"items": 1, "due": 0, "recognised": 0, "did_it": 1}


def test_an_exercise_right_once_in_box_one_is_not_did_it():
    s = _rec(review.new_state(), E, kind="exercise", confidence="unsure")
    assert s["items"][E]["box"] == 1
    assert _objective(s, "2026-12-01")["did_it"] == 0


def test_the_last_answer_is_the_one_that_counts():
    s = _rec(review.new_state(), correct=False, today="2026-12-01")
    for d in ("2026-12-02", "2026-12-05"):
        s = _rec(s, today=d)
    assert s["items"][Q]["box"] == 3
    assert _objective(s, "2026-12-05")["recognised"] == 1


def test_an_answer_before_the_last_one_is_refused_and_one_on_the_same_day_is_not():
    s = _rec(_rec(review.new_state(), today="2026-12-01"), today="2026-12-05")
    with pytest.raises(ValueError, match="already has an answer after 2026-12-03"):
        _rec(s, today="2026-12-03")
    again = _rec(s, today="2026-12-05")
    assert len(again["items"][Q]["answers"]) == 3


def test_an_item_due_today_is_counted_due():
    s = _rec(review.new_state(), correct=False, today="2026-12-01")    # due 2026-12-02
    assert _objective(s, "2026-12-01")["due"] == 0
    assert _objective(s, "2026-12-02")["due"] == 1
    assert review.summary(s, "2026-12-02")["due"] == 1


def test_a_limit_of_zero_or_less_gives_nothing():
    s = _rec(review.new_state(), correct=False, today="2026-12-01")
    assert len(review.due(s, "2026-12-05")) == 1
    assert review.due(s, "2026-12-05", limit=0) == []
    assert review.due(s, "2026-12-05", limit=-3) == []


def test_an_exam_row_keeps_whether_it_was_right():
    rows = [{"q": "2.2.9-q1", "objective": "2.2.9", "correct": True},
            {"q": "2.2.9-q2", "objective": "2.2.9", "correct": False},
            {"q": "2.2.9-q3", "objective": "2.2.9", "correct": "yes"}]
    s = review.from_exam(review.new_state(), "dp-700", rows, "2026-12-01")
    got = {k: v["answers"][0]["correct"] for k, v in s["items"].items()}
    assert got == {"dp-700/2.2.9-q1": True, "dp-700/2.2.9-q2": False, "dp-700/2.2.9-q3": False}
