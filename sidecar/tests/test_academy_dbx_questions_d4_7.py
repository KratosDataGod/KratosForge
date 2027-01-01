"""Practice-exam bank for dbx-de-associate objectives 4.1-4.4, 5.1-5.4, 6.1-6.5 and 7.1-7.4: at least 15
well-formed questions each, every source a docs.databricks.com page, and the pack's exam problems stay empty."""

from __future__ import annotations

import json
import re

import pytest

from fabric_desktop.academy import exam, registry

PACK = "dbx-de-associate"
QDIR = exam.PACKS / PACK / "questions"
OBJECTIVES = ["4.1", "4.2", "4.3", "4.4", "5.1", "5.2", "5.3", "5.4",
              "6.1", "6.2", "6.3", "6.4", "6.5", "7.1", "7.2", "7.3", "7.4"]


def _questions(objective: str) -> list[dict]:
    doc = json.loads((QDIR / f"{objective}.json").read_text(encoding="utf-8"))
    assert doc["objective"] == objective and doc["schema"] == exam.QUESTION_SCHEMA
    return doc["questions"]


@pytest.mark.parametrize("objective", OBJECTIVES)
def test_objective_has_15_well_formed_questions(objective):
    qs = _questions(objective)
    assert len(qs) >= 15
    ids = [q["id"] for q in qs]
    assert len(set(ids)) == len(ids)
    assert all(re.fullmatch(rf"{re.escape(objective)}-q\d+", i) for i in ids)
    stems = [q["stem"] for q in qs]
    assert len(set(stems)) == len(stems), "duplicate stems"
    for q in qs:
        option_ids = {o["id"] for o in q.get("options") or []}
        assert q["answer"] and set(q["answer"]) <= option_ids, q["id"]
        assert re.match(r"^https://docs\.databricks\.com/", q["source"]), q["id"]
        assert isinstance(q["version"], int) and q["version"] >= 1
        assert q["status"] in exam.STATUSES


@pytest.mark.parametrize("objective", OBJECTIVES)
def test_new_questions_are_drafts_with_four_options(objective):
    for q in _questions(objective):
        if int(q["id"].split("-q")[1]) <= 5:
            continue
        assert q["status"] == "draft" and q["version"] == 1 and q["reviewed"] == "2026-12-27", q["id"]
        assert q["type"] in ("single", "multiple") and len(q["options"]) == 4, q["id"]
        texts = " ".join(o["text"] for o in q["options"]).lower()
        assert "all of the above" not in texts and "none of the above" not in texts, q["id"]


def test_answer_letters_are_spread():
    counts: dict[str, int] = {}
    for objective in OBJECTIVES:
        for q in _questions(objective):
            if q["type"] == "single" and int(q["id"].split("-q")[1]) > 5:
                counts[q["answer"][0]] = counts.get(q["answer"][0], 0) + 1
    assert set(counts) == set("abcd")
    assert max(counts.values()) - min(counts.values()) <= 2, counts


def test_pack_exam_problems_stay_empty():
    assert exam.problems(PACK) == []
    ids = [o["id"] for o in registry.objectives(registry.certification(PACK))]
    assert all(o in ids for o in OBJECTIVES)
    assert exam.problems(PACK, ids) == []
    assert exam.source_hosts(PACK) == ("docs.databricks.com",) or "docs.databricks.com" in exam.source_hosts(PACK)


def test_drafts_load_into_the_bank():
    bank = exam.load_bank(PACK, include_drafts=True)
    for objective in OBJECTIVES:
        assert sum(1 for q in bank["questions"].values() if q["objective"] == objective) >= 15
