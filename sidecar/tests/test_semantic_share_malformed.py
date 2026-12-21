"""Semantic findings (semantic_share.analysis_rows) over damaged model definitions: a part of the wrong type anywhere in
a model.bim is either a plain ValueError naming the model, or rows that serialize and hold no expression text.
Seeded, so a failure replays; it counts cases, not time."""

from __future__ import annotations

import copy
import json
import random
from collections.abc import Iterator
from typing import Any

import pytest

from fabric_desktop import semantic_share as ss
from tests import ossie_corpus as oc

AT = "2026-12-07T00:00:00+00:00"
CASES = 150
MARK = "SUM('orders'[amount]) * 7373.7373"  # a dot: no hex run id or fingerprint can hold it
JUNK: list[Any] = [None, 0, 1.5, True, "", "x", [], {}, [None], {"name": None}, {"name": 3}, "a" * 300, -1,
                   {"expression": 5}, [{"name": "m", "expression": None}], "\x00", "\ud800"]


def _paths(value: Any, at: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    yield at
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _paths(v, (*at, k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _paths(v, (*at, i))


def _damaged(rng: random.Random, bim: dict[str, Any], paths: list[tuple[Any, ...]]) -> dict[str, Any]:
    out = copy.deepcopy(bim)
    for _ in range(rng.randint(1, 3)):
        path = rng.choice(paths)
        parent: Any = out
        try:
            for k in path[:-1]:
                parent = parent[k]
            parent[path[-1]] = copy.deepcopy(rng.choice(JUNK))
        except (KeyError, IndexError, TypeError):  # an earlier change removed this path
            continue
    return out


@pytest.mark.parametrize("seed", [1, 2, 3], ids=["s1", "s2", "s3"])
def test_a_damaged_model_is_a_plain_error_or_clean_rows(seed):
    bim = copy.deepcopy(oc.load(oc.entry("tmsl/02_rich.bim")))
    bim["model"]["tables"][0]["measures"].append({"name": "marked", "expression": MARK})
    paths = [p for p in _paths(bim) if p]
    good = copy.deepcopy(oc.load(oc.entry("tmsl/02_rich.bim")))
    star = str(oc.load(oc.entry("ossie/v02_02_star.yaml")))
    rng = random.Random(seed)
    outcomes = {"refused": 0, "read": 0}
    for _ in range(CASES):
        models = [{"workspace_id": "w", "item_id": "a", "display_name": "Damaged", "definition": _damaged(rng, bim, paths)},
                  {"workspace_id": "w", "item_id": "b", "display_name": "Good", "definition": copy.deepcopy(good)},
                  {"workspace_id": "w", "item_id": "c", "display_name": "Star", "definition": star}]
        try:
            rows = ss.analysis_rows(models, checked_at=AT)
        except ValueError as exc:
            assert "Damaged" in str(exc), str(exc)  # only the damaged model is ever refused, and by name
            outcomes["refused"] += 1
            continue
        text = json.dumps(rows)  # every row serializes
        assert "7373.7373" not in text and "SUM('orders'[amount])" not in text
        assert {a["item_id"] for a in rows["artifacts"]} == {"a", "b", "c"}
        outcomes["read"] += 1
    assert outcomes["refused"] + outcomes["read"] == CASES
    assert outcomes["read"], "some damage is only lost detail, and the check still runs"
