"""Kill tests for opportunities/analyzers.py's near-identical notebooks, OE-NEAR-NB
(docs/quality/mutation/batch-664.md).

The pair and the template group each say whether the notebooks share a default lakehouse; a pair at
exactly the share is a near copy; two copies are already a group; a pair inside one group isn't
reported again; past NEAR_MAX groups, the last one listed counts the rest; and cell numbers past ten
are counted.
"""

from __future__ import annotations

from fabric_desktop.opportunities import analyzers
from test_opportunities import _nb, _run

BASE = [f"df{i} = spark.read.table('t{i}')\ndf{i}.write.mode('append').saveAsTable('s{i}')" for i in range(10)]
OTHER = [f"x{i} = spark.read.table('u{i}')\nx{i}.write.mode('overwrite').saveAsTable('v{i}')" for i in range(9)]


def _near(r: dict) -> list[dict]:
    return [o for o in r["opportunities"] if o["rule"] == "OE-NEAR-NB"]


def _copies(prefix: str, template: list[str], n: int, lakehouse: str | None = "lh") -> list[tuple]:
    return [(f"{prefix}{i}", "Notebook", f"{prefix}{i}", _nb(template + [f"print('{prefix}{i}')"], lakehouse), None)
            for i in range(n)]


def test_a_pair_says_whether_its_default_lakehouse_is_the_same():
    other = BASE[:9] + ["print('b')"]
    same = _near(_run([("a", "Notebook", "a", _nb(BASE, "lh"), None), ("b", "Notebook", "b", _nb(other, "lh"), None)]))
    assert same[0]["evidence"][1]["kind"] == "same_lakehouse"
    apart = _near(_run([("a", "Notebook", "a", _nb(BASE, "lh1"), None), ("b", "Notebook", "b", _nb(other, "lh2"), None)]))
    assert apart[0]["evidence"][1]["kind"] == "lakehouses"


def test_a_pair_at_exactly_the_share_is_a_near_copy():
    eight = BASE[:8] + ["print('x')", "print('y')"]  # 8 of 10: exactly NEAR_SHARE
    (o,) = _near(_run([("a", "Notebook", "a", _nb(BASE), None), ("b", "Notebook", "b", _nb(eight), None)]))
    assert o["evidence"][0]["detail"]["shared"] == 8


def test_a_group_says_whether_its_default_lakehouse_is_the_same(monkeypatch):
    monkeypatch.setattr(analyzers, "NEAR_COMMON", 2)
    (o,) = _near(_run(_copies("c", BASE[:9], 3)))
    assert len(o["artifacts"]) == 3 and o["evidence"][1]["kind"] == "same_lakehouse"
    mixed = _copies("c", BASE[:9], 2) + _copies("d", BASE[:9], 1, lakehouse="other")
    (o,) = _near(_run(mixed))
    assert len(o["artifacts"]) == 3 and o["evidence"][1]["kind"] == "lakehouses"


def test_two_copies_of_a_template_are_already_a_group(monkeypatch):
    monkeypatch.setattr(analyzers, "NEAR_COMMON", 1)
    (o,) = _near(_run(_copies("c", BASE[:9], 2)))
    assert o["title"] == "2 notebooks are mostly the same code" and len(o["artifacts"]) == 2


def test_a_pair_inside_one_group_is_not_reported_again(monkeypatch):
    monkeypatch.setattr(analyzers, "NEAR_COMMON", 2)
    items = [(f"c{i}", "Notebook", f"c{i}", _nb(BASE[:9] + [f"print({i})"] + (["print('both')"] if i < 2 else [])), None)
             for i in range(3)]  # c0 and c1 also share a cell no other notebook has
    (o,) = _near(_run(items))
    assert len(o["artifacts"]) == 3


def test_past_near_max_groups_the_last_one_listed_counts_the_rest(monkeypatch):
    monkeypatch.setattr(analyzers, "NEAR_COMMON", 2)
    monkeypatch.setattr(analyzers, "NEAR_MAX", 1)
    (o,) = _near(_run(_copies("a", BASE[:9], 4) + _copies("b", OTHER, 3)))
    assert len(o["artifacts"]) == 4
    more = o["evidence"][-1]
    assert more["kind"] == "more_groups" and more["detail"]["left"] == 1
    assert more["text"] == "1 more group of near-identical notebooks wasn't listed, because only the 1 largest are."


def test_only_the_last_group_listed_counts_the_rest(monkeypatch):
    monkeypatch.setattr(analyzers, "NEAR_COMMON", 2)
    monkeypatch.setattr(analyzers, "NEAR_MAX", 2)
    third = [f"y{i} = {i}" for i in range(9)]
    near = _near(_run(_copies("a", BASE[:9], 5) + _copies("b", OTHER, 4) + _copies("c", third, 3)))
    assert sorted(len(o["artifacts"]) for o in near) == [4, 5]  # the 3 copies of the third are only counted
    more = [e["detail"]["left"] for o in near for e in o["evidence"] if e["kind"] == "more_groups"]
    assert more == [1]


def test_cells_are_named_and_past_ten_counted():
    assert analyzers._cells([4]) == "cell 4"
    assert analyzers._cells([3, 7]) == "cells 3 and 7"
    assert analyzers._cells([3, 7, 9]) == "cells 3, 7 and 9"
    assert analyzers._cells(list(range(1, 11))) == "cells 1, 2, 3, 4, 5, 6, 7, 8, 9 and 10"
    assert analyzers._cells(list(range(1, 12))) == "cells 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 and 1 more"
    assert analyzers._cells(list(range(1, 14))) == "cells 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 and 3 more"
