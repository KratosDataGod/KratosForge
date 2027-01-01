"""Databricks practice questions: the right answer isn't given away by being the longest option."""

from __future__ import annotations

import json
import re

from fabric_desktop.academy import registry

QUESTIONS = registry.ROOT / "dbx-de-associate" / "questions"


def _key_is_only_longest() -> list[tuple[int, bool]]:
    """(question number, whether the key is strictly longer than every other option) per single-answer question."""
    out = []
    for path in sorted(QUESTIONS.glob("*.json")):
        for q in json.loads(path.read_text(encoding="utf-8"))["questions"]:
            if q["type"] != "single":
                continue
            sizes = {o["id"]: len(o["text"]) for o in q["options"]}
            key = q["answer"][0]
            out.append((int(re.sub(r"^.*-q", "", q["id"])), all(sizes[key] > n for k, n in sizes.items() if k != key)))
    return out


def test_the_key_is_rarely_the_only_longest_option():
    rows = _key_is_only_longest()
    longest = sum(flag for _, flag in rows)
    assert len(rows) > 400 and longest / len(rows) <= 0.30, f"{longest} of {len(rows)}"


def test_the_original_questions_alone_are_balanced_too():
    rows = [flag for n, flag in _key_is_only_longest() if n <= 5]
    assert len(rows) > 100 and sum(rows) / len(rows) <= 0.30, f"{sum(rows)} of {len(rows)}"


def test_the_added_questions_alone_are_balanced_too():
    rows = [flag for n, flag in _key_is_only_longest() if n >= 6]
    assert len(rows) > 250 and sum(rows) / len(rows) <= 0.30, f"{sum(rows)} of {len(rows)}"
