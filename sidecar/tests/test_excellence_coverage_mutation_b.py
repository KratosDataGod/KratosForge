"""excellence/coverage.py paths its first mutation run (batch 728, docs/quality/mutation/batch-728.md) found
untested: text cut at exactly 256 characters, a value that isn't text, the reason caps by their numbers,
reasons with equal counts in text order, and a not-applicable outcome with no text."""

from __future__ import annotations

from fabric_desktop.excellence import catalog, coverage as cv

REG = catalog.registry()


def row(t: str, state: str, reason: str | None = None) -> dict:
    return {"item": {"id": "x", "item_type": t}, "state": state, "reason": reason, "controls": [],
            "evidence_kinds": []}


def test_text_of_exactly_256_characters_is_kept_whole():
    assert cv.cut("a" * 256) == "a" * 256
    assert cv.cut("a" * 257) == "a" * 255 + "…"


def test_a_value_that_isnt_text_is_written_as_text():
    assert cv.cut(12345) == "12345" and cv.cut(None) == "None"


def test_ten_reasons_are_listed_and_the_rest_counted():
    rows = [row("Notebook", "not_inspected", f"r{i:02d}") for i in range(11)]
    t = cv.by_type(rows, REG)["types"][0]
    assert [r["reason"] for r in t["reasons"]] == [f"r{i:02d}" for i in range(10)] and t["more_reasons"] == 1
    few = cv.by_type(rows[:2], REG)["types"][0]
    assert len(few["reasons"]) == 2 and few["more_reasons"] == 0


def test_reasons_with_equal_counts_are_in_text_order():
    rows = [row("Notebook", "not_inspected", r) for r in ("b reason", "a reason", "c reason", "c reason")]
    t = cv.by_type(rows, REG)["types"][0]
    assert t["reasons"] == [{"reason": "c reason", "items": 2}, {"reason": "a reason", "items": 1},
                            {"reason": "b reason", "items": 1}]


def test_fifty_unlisted_workspaces_are_listed_and_the_rest_counted():
    gone = [{"id": f"w{i:02d}"} for i in range(51)]
    got = cv.by_type([], REG, gone)
    assert [w["id"] for w in got["unlisted_workspaces"]] == [f"w{i:02d}" for i in range(50)]
    assert got["more_unlisted"] == 1


def test_a_not_applicable_outcome_without_text_adds_nothing_to_the_reason():
    inv = [{"id": "i1", "item_type": "Notebook", "name": "nb"}]
    outs = [{"subject": {"id": "i1"}, "control_id": c, "outcome": "not_applicable", "text": text, "evidence_ids": []}
            for c, text in (("FEA-A", ""), ("FEA-B", "It has no schedule."))]
    got = cv.items(inv, outs, REG, [])[0]
    assert got["state"] == "not_inspected"
    assert got["reason"] == "No control applies to this item. It has no schedule."
