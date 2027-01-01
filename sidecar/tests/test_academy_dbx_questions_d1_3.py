"""Practice-exam bank for dbx-de-associate objectives 1.1, 1.2, 2.1-2.7 and 3.1-3.7: 15 questions each."""

from __future__ import annotations

import collections
import json
import re

import pytest

from fabric_desktop.academy import exam, registry

DBX = "dbx-de-associate"
OBJECTIVES = ["1.1", "1.2"] + [f"2.{n}" for n in range(1, 8)] + [f"3.{n}" for n in range(1, 8)]
QDIR = exam.PACKS / DBX / "questions"


def _questions(obj: str) -> list[dict]:
    return json.loads((QDIR / f"{obj}.json").read_text(encoding="utf-8"))["questions"]


@pytest.mark.parametrize("obj", OBJECTIVES)
def test_objective_has_fifteen_valid_questions(obj):
    qs = _questions(obj)
    assert len(qs) >= 15
    ids = [q["id"] for q in qs]
    assert len(set(ids)) == len(ids)
    assert {f"{obj}-q{n}" for n in range(1, 16)} <= set(ids)
    for q in qs:
        opts = {o["id"] for o in q.get("options") or []}
        assert q["answer"] and set(q["answer"]) <= opts, q["id"]
        assert re.match(r"^https://docs\.databricks\.com/", q["source"]), q["id"]


@pytest.mark.parametrize("obj", OBJECTIVES)
def test_new_questions_are_draft_four_option_choices(obj):
    new = [q for q in _questions(obj) if int(q["id"].split("-q")[1]) >= 6]
    assert len(new) == 10
    stems = [q["stem"] for q in _questions(obj)]
    assert len(set(stems)) == len(stems)
    for q in new:
        assert q["status"] == "draft" and q["version"] == 1 and q["reviewed"] == "2026-12-27"
        assert q["type"] in ("single", "multiple") and len(q["options"]) == 4
        assert all("all of the above" not in o["text"].lower() for o in q["options"])


def test_new_answer_letters_are_spread_evenly():
    counts = collections.Counter(a for obj in OBJECTIVES for q in _questions(obj)
                                 if int(q["id"].split("-q")[1]) >= 6 for a in q["answer"])
    assert set(counts) == set("abcd")
    assert max(counts.values()) - min(counts.values()) <= len(OBJECTIVES)


def test_exam_and_pack_problems_stay_empty():
    ids = [o["id"] for o in registry.objectives(registry.certification(DBX))]
    assert exam.problems(DBX, ids) == []
    assert [p for p in registry.problems() if p.startswith(DBX)] == []
    bank = exam.load_bank(DBX, include_drafts=True)
    assert all(f"{obj}-q15" in bank["questions"] for obj in OBJECTIVES)
