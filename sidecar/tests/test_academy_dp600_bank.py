"""DP-600 question bank (WR-883): well formed, original, explains every wrong option, and gives no
answer away by option position or length. Also checks that no DP-600 stem repeats a DP-700 one."""

from __future__ import annotations

import re

import pytest

from fabric_desktop.academy import exam, registry

PACK = "dp-600"


@pytest.fixture(scope="module")
def bank():
    return exam.load_bank(PACK, include_drafts=True)


def _singles(bank):
    return [q for q in bank["questions"].values() if q["type"] == "single"]


def test_bank_has_no_problems_and_only_names_dp600_objectives(bank):
    assert exam.problems(PACK) == []
    ids = {o["id"] for o in registry.objectives(registry.certification(PACK))}
    assert bank["questions"]
    assert {q["objective"] for q in bank["questions"].values()} <= ids


def test_every_question_cites_microsoft_learn(bank):
    for q in bank["questions"].values():
        assert q["source"].startswith("https://learn.microsoft.com/"), q["id"]


def test_choice_explanations_say_why_each_wrong_option_is_wrong(bank):
    for q in bank["questions"].values():
        if q["type"] not in ("single", "multiple"):
            assert len(q["explanation"]) > 80, q["id"]
            continue
        named = set(re.findall(r"\(([a-h])\)", q["explanation"]))
        wrong = {o["id"] for o in q["options"]} - set(q["answer"])
        assert wrong <= named, f"{q['id']} doesn't explain {sorted(wrong - named)}"


def test_answer_positions_are_spread(bank):
    singles = [q["answer"][0] for q in _singles(bank)]
    assert max(singles.count(x) for x in set(singles)) < 0.4 * len(singles)
    for q in bank["questions"].values():
        if q["type"] == "order":
            assert q["answer"] != sorted(q["answer"]), q["id"]


def test_option_length_is_not_a_cue_either_way(bank):
    singles = _singles(bank)
    longest = shortest = 0
    for q in singles:
        lengths = {o["id"]: len(o["text"]) for o in q["options"]}
        key = lengths.pop(q["answer"][0])
        longest += key > max(lengths.values())
        shortest += key < min(lengths.values())
    assert longest < 0.35 * len(singles), f"key longest in {longest} of {len(singles)}"
    assert shortest < 0.35 * len(singles), f"key shortest in {shortest} of {len(singles)}"
    # A key that is almost never the longest (or shortest) option is a cue too.
    assert longest >= 0.10 * len(singles), f"key longest in only {longest} of {len(singles)}"
    assert shortest >= 0.10 * len(singles), f"key shortest in only {shortest} of {len(singles)}"


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def test_no_stem_repeats_within_dp600_or_from_dp700(bank):
    seen: dict[str, str] = {}
    for q in bank["questions"].values():
        stem = _norm(q["stem"])
        assert stem not in seen, f"{q['id']} repeats {seen.get(stem)}"
        seen[stem] = q["id"]
    for q in exam.load_bank("dp-700", include_drafts=True)["questions"].values():
        assert _norm(q["stem"]) not in seen, f"{seen.get(_norm(q['stem']))} repeats DP-700 {q['id']}"


def test_pack_stays_hidden_while_planned():
    # The bank can grow while the pack is planned; learners and exams can't reach it yet.
    assert registry.pack(PACK)["status"] == registry.PLANNED
    assert PACK not in registry.learner_pack_ids()
    with pytest.raises(ValueError):
        registry.learner_pack(PACK)
