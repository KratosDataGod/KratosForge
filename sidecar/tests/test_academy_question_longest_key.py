"""Every pack's question bank: the right answer isn't given away by being the longest option (CPC-027).

A learner who always picks the longest option should do no better than chance plus a little. For each
pack, among single-answer questions (live and draft, not retired), the key may be the only longest option
in at most 30% of them. With four options chance is 25%, so a bank near it gives nothing away.
"""

from __future__ import annotations

import pytest

from fabric_desktop.academy import exam, registry

MAX_SHARE = 0.30
PACKS = [p for p in registry.pack_ids() if (registry.ROOT / p / "questions").is_dir()]


def _longest_key(bank: dict) -> tuple[int, int, list[str]]:
    total, ids = 0, []
    for qid, q in sorted(bank["questions"].items()):
        if q.get("type") != "single":
            continue
        sizes = {o["id"]: len(o["text"]) for o in q["options"]}
        key = q["answer"][0]
        total += 1
        if all(sizes[key] > n for k, n in sizes.items() if k != key):
            ids.append(qid)
    return len(ids), total, ids


@pytest.mark.parametrize("pack", PACKS)
def test_the_key_is_rarely_the_only_longest_option(pack):
    longest, total, ids = _longest_key(exam.load_bank(pack, include_drafts=True))
    assert total, f"{pack} has no single-answer questions to check"
    assert longest / total <= MAX_SHARE, (
        f"{pack}: the key is the only longest option in {longest} of {total} single-answer questions "
        f"({longest / total:.0%}, at most {MAX_SHARE:.0%}). Lengthen the wrong options or tighten the key in some of: "
        + ", ".join(ids[:20]) + (" ..." if len(ids) > 20 else ""))


def test_the_check_counts_only_a_key_that_is_strictly_longest():
    bank = {"questions": {
        "x-q1": {"type": "single", "answer": ["a"], "options": [{"id": "a", "text": "longer one"}, {"id": "b", "text": "short"}]},
        "x-q2": {"type": "single", "answer": ["a"], "options": [{"id": "a", "text": "same"}, {"id": "b", "text": "size"}]},
        "x-q3": {"type": "single", "answer": ["b"], "options": [{"id": "a", "text": "the long wrong one"}, {"id": "b", "text": "key"}]},
        "x-q4": {"type": "multiple", "answer": ["a", "b"], "options": [{"id": "a", "text": "long long"}, {"id": "b", "text": "x"}]},
    }}
    assert _longest_key(bank) == (1, 3, ["x-q1"])
