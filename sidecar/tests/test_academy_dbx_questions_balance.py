"""Databricks practice questions: the right answer isn't given away by being the longest option."""

from __future__ import annotations

import json
import re

from fabric_desktop.academy import registry

QUESTIONS = registry.ROOT / "dbx-de-associate" / "questions"


def test_the_key_is_rarely_the_only_longest_option():
    total = longest = 0
    for path in sorted(QUESTIONS.glob("*.json")):
        for q in json.loads(path.read_text(encoding="utf-8"))["questions"]:
            if q["type"] != "single" or int(re.sub(r"^.*-q", "", q["id"])) < 6:
                continue
            sizes = {o["id"]: len(o["text"]) for o in q["options"]}
            key = q["answer"][0]
            total += 1
            longest += all(sizes[key] > n for k, n in sizes.items() if k != key)
    assert total > 250 and longest / total <= 0.30, f"{longest} of {total}"
