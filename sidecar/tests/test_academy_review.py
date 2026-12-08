"""ACP-04: spaced review. Fixed Leitner intervals, confidence that keeps a guess from counting as knowing,
recognised kept apart from did it, an exposure cap so repetition can't pass for knowledge, and weak objectives."""

from __future__ import annotations

import pytest

from fabric_desktop.academy import review

Q = "dp-700/2.2.9-q1"
OBJ = "dp-700:2.2.9"


def _rec(state, item=Q, *, correct=True, confidence="sure", today="2026-12-01", kind="question", objective=OBJ):
    return review.record(state, item, kind=kind, objective=objective, correct=correct, confidence=confidence,
                         today=today)


def test_sure_right_answers_climb_the_boxes_on_fixed_intervals():
    assert review.INTERVALS == (1, 3, 7, 16, 35)
    s, got = review.new_state(), []
    for d in ("2026-12-01", "2026-12-03", "2026-12-06", "2026-12-13", "2026-12-29", "2027-02-02"):
        s = _rec(s, today=d)
        got.append((s["items"][Q]["box"], s["items"][Q]["due"]))
    assert got == [(2, "2026-12-04"), (3, "2026-12-10"), (4, "2026-12-22"), (5, "2027-01-17"),
                   (5, "2027-02-02"), (5, "2027-03-09")]


def test_a_wrong_answer_goes_back_to_box_one_due_tomorrow():
    s = _rec(_rec(_rec(review.new_state()), today="2026-12-04"), correct=False, confidence="sure", today="2026-12-11")
    assert s["items"][Q]["box"] == 1 and s["items"][Q]["due"] == "2026-12-12"


@pytest.mark.parametrize("confidence", ["guessed", "unsure"])
def test_a_right_but_unsure_answer_stays_in_its_box(confidence):
    s = _rec(_rec(review.new_state()), confidence=confidence, today="2026-12-04")
    assert s["items"][Q]["box"] == 2 and s["items"][Q]["due"] == "2026-12-07"


def test_record_leaves_its_input_alone_and_is_deterministic():
    s0 = review.new_state()
    a, b = _rec(s0), _rec(s0)
    assert s0 == review.new_state() and a == b


def test_due_orders_most_overdue_then_lowest_box():
    s = review.new_state()
    s = _rec(s, "dp-700/a", today="2026-12-01")                      # box 2, due 12-04
    s = _rec(s, "dp-700/b", correct=False, today="2026-12-01")       # box 1, due 12-02
    s = _rec(s, "dp-700/c", correct=False, today="2026-12-03")       # box 1, due 12-04
    assert [r["item"] for r in review.due(s, "2026-12-04")] == ["dp-700/b", "dp-700/c", "dp-700/a"]
    assert [r["item"] for r in review.due(s, "2026-12-02")] == ["dp-700/b"]
    assert review.due(s, "2026-12-01") == []
    assert len(review.due(s, "2026-12-04", limit=1)) == 1


def test_due_puts_the_most_overdue_first_even_against_box_and_id():
    s = review.new_state()
    s = _rec(s, "dp-700/z", today="2026-11-28")                      # box 2, due 12-01: 3 days overdue
    s = _rec(s, "dp-700/a", correct=False, today="2026-12-03")       # box 1, due 12-04: due today
    assert [r["item"] for r in review.due(s, "2026-12-04")] == ["dp-700/z", "dp-700/a"]


def test_repetition_stops_counting_toward_knowledge():
    s = review.new_state()
    for d in ("2026-12-01", "2026-12-02", "2026-12-03"):
        assert review.counts_for_knowledge(s, Q, d)
        s = _rec(s, today=d)
    assert not review.counts_for_knowledge(s, Q, "2026-12-04")
    s = _rec(s, today="2026-12-04")
    assert [a["counted"] for a in s["items"][Q]["answers"]] == [True, True, True, False]
    assert review.counts_for_knowledge(s, Q, "2027-01-02")           # 30 days on, the early answers drop out


def test_recognised_and_did_it_are_kept_apart():
    s = review.new_state()
    for d in ("2026-12-01", "2026-12-04", "2026-12-11"):
        s = _rec(s, today=d)                                          # a question to box 4, sure
        s = _rec(s, "dp-700/E37", kind="exercise", today=d)          # an exercise to box 4
    s = _rec(s, "dp-700/2.2.9-q2", confidence="guessed", today="2026-12-11")
    got = review.summary(s, "2026-12-11")["objectives"][OBJ]
    assert got == {"items": 3, "due": 0, "recognised": 1, "did_it": 1}


def test_an_objective_answered_wrong_repeatedly_is_weak():
    s = review.new_state()
    s = _rec(s, "dp-700/1.3.1-q1", objective="dp-700:1.3.1", correct=False, today="2026-12-01")
    s = _rec(s, "dp-700/1.3.1-q2", objective="dp-700:1.3.1", correct=False, today="2026-12-02")
    s = _rec(s, correct=False, today="2026-12-02")
    weak = review.weak_objectives(s, "2026-12-03")
    assert weak == [{"objective": "dp-700:1.3.1", "wrong": 2, "items": ["dp-700/1.3.1-q1", "dp-700/1.3.1-q2"]}]
    assert review.weak_objectives(s, "2027-01-10") == []


def test_finished_exam_rows_seed_the_history_without_claiming_confidence():
    rows = [{"q": "2.2.9-q1", "objective": "2.2.9", "correct": True},
            {"q": "1.1.1-q2", "objective": "1.1.1", "correct": False},
            {"n": 3, "q": "gone", "missing": True}]
    s = review.from_exam(review.new_state(), "dp-700", rows, "2026-12-01")
    assert set(s["items"]) == {"dp-700/2.2.9-q1", "dp-700/1.1.1-q2"}
    assert s["items"]["dp-700/2.2.9-q1"]["box"] == 1                 # right but unsure: stays
    assert s["items"]["dp-700/1.1.1-q2"]["answers"][0]["confidence"] == "unsure"


@pytest.mark.parametrize("kwargs, words", [
    ({"confidence": "certain"}, "confidence is one of"),
    ({"kind": "video"}, "kind is one of"),
    ({"objective": "2.2.9"}, "objective is <pack>"),
    ({"today": "12/01/2026"}, "A day is YYYY-MM-DD"),
    ({"correct": 1}, "correct is true or false"),
    ({"item": "../x"}, "Not an item id"),
])
def test_bad_input_is_refused(kwargs, words):
    with pytest.raises(ValueError, match=words):
        _rec(review.new_state(), **kwargs)


def test_history_cant_be_rewritten_or_change_kind():
    s = _rec(review.new_state(), today="2026-12-05")
    with pytest.raises(ValueError, match="already has an answer after"):
        _rec(s, today="2026-12-04")
    with pytest.raises(ValueError, match="was recorded as a question"):
        _rec(s, kind="exercise", today="2026-12-06")
    with pytest.raises(ValueError, match="Not a review history"):
        review.due({"items": {}}, "2026-12-01")
