"""ACP-07 WR-758: spaced review kept on this PC (academy/reviewstore.py) and its engine calls. Finished exams fill
it once each; only single and multiple answer questions are reviewed here; answers are checked against the shipped
bank; a hand-edited file is read field by field and never puts its own words on screen."""

from __future__ import annotations

import datetime as dt
import json

import pytest

from fabric_desktop import audit, server
from fabric_desktop.academy import exam, review, reviewstore
from fabric_desktop.academy_exam_service import AcademyExamMixin
from fabric_desktop.academy_service import METHODS, AcademyMixin

TODAY = dt.date.today().isoformat()
PACK = "dp-700"


class _Svc(AcademyMixin, AcademyExamMixin):
    def __init__(self, root):
        self.root = root

    def _profile_path(self):
        return self.root / "profile.json"

    def _progress_record(self, row):
        pass


@pytest.fixture
def svc(tmp_path):
    return _Svc(tmp_path)


def _seed(root, *items, box=1, due=TODAY):
    state = review.new_state()
    for qid, obj in items:
        state["items"][f"{PACK}/{qid}"] = {"kind": "question", "objective": f"{PACK}:{obj}", "box": box, "due": due,
                                           "answers": [{"day": "2026-01-02", "correct": True, "confidence": "unsure", "counted": True}]}
    reviewstore.save(root, {**state, "imported": []})


def test_methods_are_served_and_audited():
    assert {"academy_review", "academy_review_answer"} <= METHODS <= server.METHODS
    assert audit.audited("academy_review") and audit.audited("academy_review_answer")


def test_empty_review_and_a_finished_exam_fills_it_once(svc, tmp_path):
    out = svc.academy_review(PACK)
    assert out["due_count"] == 0 and out["items"] == 0 and out["due"] == []
    assert not reviewstore.path(tmp_path).exists()
    v = svc.academy_exam_start(PACK, "practice")
    svc.academy_exam_finish(v["id"])
    out = svc.academy_review(PACK)
    bank = exam.load_bank(PACK)
    asked = [it["q"] for it in v["items"] if bank["questions"][it["q"]]["type"] in reviewstore.REVIEWED_TYPES]
    assert out["items"] == len(asked) > 0 and out["due_count"] == 0 and out["tomorrow"] == len(asked)
    assert out["boxes"][0]["items"] == len(asked)
    again = svc.academy_review(PACK)
    assert again["items"] == out["items"]                      # imported once
    stored = json.loads(reviewstore.path(tmp_path).read_text(encoding="utf-8"))
    assert stored["imported"] == [v["id"]]


def test_due_questions_never_carry_the_answer(svc, tmp_path):
    _seed(tmp_path, ("1.1.1-q1", "1.1.1"), ("1.1.1-q3", "1.1.1"), ("1.1.4-q8", "1.1.4"))
    out = svc.academy_review(PACK)
    assert [q["item"] for q in out["due"]] == ["dp-700/1.1.1-q1", "dp-700/1.1.1-q3"]   # an ordering one isn't served
    q1, q3 = out["due"]
    assert q1["type"] == "single" and q1["picks"] == 1 and q3["type"] == "multiple" and q3["picks"] == 3
    assert all(set(q) == {"item", "objective", "box", "type", "stem", "options", "picks", "seen", "last"} for q in out["due"])
    assert all(set(o) == {"id", "text"} for q in out["due"] for o in q["options"])
    assert q1["seen"] == 1 and q1["last"] == "2026-01-02" and q1["objective"] == "1.1.1"


def test_answer_moves_only_on_sure_and_right(svc, tmp_path):
    _seed(tmp_path, ("1.1.1-q1", "1.1.1"), ("1.1.1-q2", "1.1.1"), ("1.1.1-q4", "1.1.1"), box=2)
    r = svc.academy_review_answer(PACK, "dp-700/1.1.1-q1", ["c"], "unsure")
    assert r["correct"] and r["box"] == 2 and r["gap_days"] == 3 and r["sure_gap_days"] == 7 and r["key"] == ["c"]
    assert r["explanation"] and r["source"].startswith("https://learn.microsoft.com/")
    r = svc.academy_review_answer(PACK, "dp-700/1.1.1-q2", ["d"], "sure")
    assert r["correct"] and r["box"] == 3 and r["gap_days"] == 7 and r["sure_gap_days"] is None
    r = svc.academy_review_answer(PACK, "dp-700/1.1.1-q4", ["b"], "sure")
    assert not r["correct"] and r["box"] == 1 and r["gap_days"] == 1
    out = svc.academy_review(PACK)
    assert out["due_count"] == 0
    assert [b["items"] for b in out["boxes"]] == [1, 1, 1, 0, 0]


@pytest.mark.parametrize(("item", "choice", "conf", "words"), [
    ("dp-700/1.1.1-q9", ["a"], "sure", "isn't in your review"),
    ("dbx-de-associate/x", ["a"], "sure", "isn't in your review"),
    ("dp-700/1.1.1-q1", ["z"], "sure", "options"),
    ("dp-700/1.1.1-q1", [], "sure", "options"),
    ("dp-700/1.1.1-q1", "c", "sure", "options"),
    ("dp-700/1.1.1-q1", [1], "sure", "options"),
    ("dp-700/1.1.1-q1", ["c"], "very", "confidence"),
    ("dp-700/1.1.4-q8", ["a"], "sure", "can't be reviewed here"),
])
def test_bad_answers_are_refused_and_nothing_changes(svc, tmp_path, item, choice, conf, words):
    _seed(tmp_path, ("1.1.1-q1", "1.1.1"), ("1.1.4-q8", "1.1.4"))
    before = reviewstore.path(tmp_path).read_bytes()
    with pytest.raises(ValueError, match=words):
        svc.academy_review_answer(PACK, item, choice, conf)
    assert reviewstore.path(tmp_path).read_bytes() == before


@pytest.mark.parametrize("pid", ["dp-600", "nope", "../dp-700"])
def test_planned_or_unknown_packs_are_refused(svc, tmp_path, pid):
    with pytest.raises(ValueError):
        svc.academy_review(pid)
    with pytest.raises(ValueError):
        svc.academy_review_answer(pid, "dp-700/1.1.1-q1", ["c"], "sure")
    assert not (tmp_path / "academy").exists()


@pytest.mark.parametrize("damage", [
    lambda v: v.update(kind="video"), lambda v: v.update(objective="<b>"), lambda v: v.update(box=9),
    lambda v: v.update(box=True), lambda v: v.update(due="soon"), lambda v: v.update(answers="x"),
    lambda v: v["answers"].append({"day": "2026-01-01", "correct": True, "confidence": "sure", "counted": True}),
    lambda v: v["answers"].append({"day": "2026-02-01", "correct": "yes", "confidence": "sure", "counted": True}),
    lambda v: v.update(answers=[{"day": "2026-01-01", "correct": True, "confidence": "sure", "counted": True}] * 401),
])
def test_an_item_that_doesnt_pass_is_dropped_and_the_rest_stay(svc, tmp_path, damage):
    _seed(tmp_path, ("1.1.1-q1", "1.1.1"), ("1.1.1-q2", "1.1.1"))
    doc = json.loads(reviewstore.path(tmp_path).read_text(encoding="utf-8"))
    damage(doc["items"]["dp-700/1.1.1-q1"])
    reviewstore.path(tmp_path).write_text(json.dumps(doc), encoding="utf-8")
    assert [q["item"] for q in svc.academy_review(PACK)["due"]] == ["dp-700/1.1.1-q2"]


@pytest.mark.parametrize("doc", [[], {"schema": "x", "items": {}}, {"schema": review.SCHEMA, "items": []},
                                 {"schema": review.SCHEMA, "items": {}, "imported": "x"}])
def test_a_file_that_isnt_a_history_reads_as_empty(svc, tmp_path, doc):
    p = reviewstore.path(tmp_path)
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(doc), encoding="utf-8")
    assert svc.academy_review(PACK)["items"] == 0


def test_a_bad_item_id_never_reaches_the_screen(svc, tmp_path):
    _seed(tmp_path, ("1.1.1-q1", "1.1.1"))
    doc = json.loads(reviewstore.path(tmp_path).read_text(encoding="utf-8"))
    doc["items"]["dp-700/<img src=x>"] = doc["items"]["dp-700/1.1.1-q1"]
    doc["items"]["dp-700/../../x"] = doc["items"]["dp-700/1.1.1-q1"]
    reviewstore.path(tmp_path).write_text(json.dumps(doc), encoding="utf-8")
    assert [q["item"] for q in svc.academy_review(PACK)["due"]] == ["dp-700/1.1.1-q1"]


def test_a_file_that_isnt_json_is_set_aside(svc, tmp_path):
    p = reviewstore.path(tmp_path)
    p.parent.mkdir(parents=True)
    p.write_text("{nope", encoding="utf-8")
    assert svc.academy_review(PACK)["items"] == 0
    assert not p.exists()


def test_summary_counts_recognized_and_weak(svc, tmp_path):
    _seed(tmp_path, ("1.1.1-q1", "1.1.1"), ("1.1.1-q2", "1.1.1"), box=3)
    svc.academy_review_answer(PACK, "dp-700/1.1.1-q1", ["c"], "sure")
    svc.academy_review_answer(PACK, "dp-700/1.1.1-q2", ["a"], "sure")
    st = reviewstore.load(tmp_path)
    st["items"]["dp-700/1.1.1-q2"]["due"] = TODAY
    reviewstore.save(tmp_path, st)
    out = svc.academy_review(PACK)
    row = out["objectives"][0]
    assert row["id"] == "1.1.1" and row["recognised"] == 1 and row["questions"] == 2 and row["exercises"] == 0
    assert row["text"] == "Configure Spark workspace settings"
