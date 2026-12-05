"""OE-NEAR-NB: notebooks that are mostly, but not exactly, the same code (opportunities/analyzers.py)."""

from __future__ import annotations

from fabric_desktop.opportunities import analyzers, share
from test_opportunities import _daily, _nb, _rules, _run

BASE = [f"df{i} = spark.read.table('t{i}')\ndf{i}.write.mode('append').saveAsTable('s{i}')" for i in range(10)]


def _near(r: dict) -> list[dict]:
    return [o for o in r["opportunities"] if o["rule"] == "OE-NEAR-NB"]


def test_nine_of_ten_cells_the_same_is_a_near_copy_with_no_capacity_claimed():
    other = BASE[:9] + ["df9 = spark.read.table('t9').where('region = \"EU\"')\ndf9.write.saveAsTable('s9')"]
    r = _run([("a", "Notebook", "nb_a", _nb(BASE), _daily(30, 60)), ("b", "Notebook", "nb_b", _nb(other), _daily(30, 60))])
    (o,) = _near(r)
    assert o["action"] == "consolidate" and o["confidence"] == "medium" and o["counted"] is False
    assert o["affects"] == [] and o["impact"]["basis"] == "maintenance" and "No capacity saving is claimed" in o["impact"]["note"]
    ev = o["evidence"][0]
    assert ev["kind"] == "near_identical_code" and ev["detail"]["shared"] == 9 and ev["detail"]["only"] == [[10], [10]]
    assert "9 of 10 code cells are the same" in ev["text"] and "has its own cell 10." in ev["text"]
    assert {a["role"] for a in o["artifacts"]} == {"change"} and "OE-DUP-NB" not in _rules(r)
    assert share.rule_id(o["rule"]) == "oe.near-nb"


def test_identical_notebooks_are_left_to_the_duplicate_rule():
    r = _run([("a", "Notebook", "a", _nb(BASE), _daily(3, 10)), ("b", "Notebook", "b", _nb(BASE), _daily(3, 10))])
    assert "OE-DUP-NB" in _rules(r) and _near(r) == []


def test_below_the_share_or_with_too_little_code_isnt_a_near_copy():
    seven = BASE[:7] + ["x = 1", "y = 2", "z = 3"]
    assert _near(_run([("a", "Notebook", "a", _nb(BASE), None), ("b", "Notebook", "b", _nb(seven), None)])) == []
    tiny = ["a = 1", "b = 2"]
    assert _near(_run([("a", "Notebook", "a", _nb(tiny), None), ("b", "Notebook", "b", _nb(tiny + ["c = 3"]), None)])) == []


def test_comments_and_spacing_dont_make_cells_differ_and_order_doesnt_hide_a_match():
    noisy = [c.replace("\n", "  # note\n") for c in BASE[:9]] + ["print('different')"]
    (o,) = _near(_run([("a", "Notebook", "a", _nb(BASE), None), ("b", "Notebook", "b", _nb(list(reversed(noisy))), None)]))
    assert o["evidence"][0]["detail"]["shared"] == 9


def test_the_same_pair_has_the_same_id_whatever_order_it_is_read_in():
    other = BASE[:9] + ["print('x')"]
    one = _near(_run([("a", "Notebook", "a", _nb(BASE), None), ("b", "Notebook", "b", _nb(other), None)]))
    two = _near(_run([("b", "Notebook", "b", _nb(other), None), ("a", "Notebook", "a", _nb(BASE), None)]))
    assert one[0]["id"] == two[0]["id"] and one[0]["title"] == two[0]["title"]


def test_common_setup_cells_alone_dont_make_candidates(monkeypatch):
    monkeypatch.setattr(analyzers, "NEAR_COMMON", 2)
    setup = ["import os", "import sys", "import json"]
    items = [(f"n{i}", "Notebook", f"n{i}", _nb(setup + [f"print({i})"]), None) for i in range(4)]
    assert _near(_run(items)) == []


def test_only_the_most_alike_pairs_are_listed_and_the_rest_are_counted(monkeypatch):
    monkeypatch.setattr(analyzers, "NEAR_MAX", 2)
    items = [(f"n{i}", "Notebook", f"n{i}", _nb(BASE[:9] + [f"print({i})"]), None) for i in range(3)]
    near = _near(_run(items))
    assert len(near) == 2  # 3 pairs found
    assert near[-1]["evidence"][-1]["kind"] == "more_pairs" and near[-1]["evidence"][-1]["detail"]["left"] == 1
    assert near[-1]["evidence"][-1]["text"] == "1 more near-identical pair wasn't listed, because only the 2 most alike are."


def _copies(n: int) -> list[tuple]:
    """n copies of one 9-cell template, each with one cell of its own."""
    return [(f"c{i:02d}", "Notebook", f"c{i:02d}", _nb(BASE[:9] + [f"print({i})"]), None) for i in range(n)]


def test_fifty_template_copies_are_still_pairs():
    near = _near(_run(_copies(50)))  # each template cell is in 50 notebooks: not common
    assert len(near) == analyzers.NEAR_MAX and all(len(o["artifacts"]) == 2 for o in near)
    more = [e for o in near for e in o["evidence"] if e["kind"] == "more_pairs"]
    assert [e["detail"]["left"] for e in more] == [1225 - analyzers.NEAR_MAX]  # 50 * 49 / 2 pairs


def test_past_fifty_template_copies_are_one_group_not_silence():
    near = _near(_run(_copies(51)))  # each template cell is in 51 notebooks: common, so pairs can't find them
    assert len(near) == 1
    o = near[0]
    assert o["title"] == "51 notebooks are mostly the same code" and len(o["artifacts"]) == 51
    assert o["current"] == "51 notebooks share the same 9 code cells, and the rest differ."
    ev = o["evidence"][0]
    assert ev["kind"] == "near_identical_code" and ev["text"] == (
        "9 code cells are the same in all 51 notebooks once comments, spacing and docstrings are set aside. "
        "All 51 also have cells of their own.")
    assert ev["detail"]["only"][0] == [10]
    assert o["affects"] == [] and o["impact"]["basis"] == "maintenance" and o["confidence"] == "medium"


def test_identical_template_copies_are_left_to_the_duplicate_rule():
    same = [(f"c{i:02d}", "Notebook", f"c{i:02d}", _nb(BASE[:9]), None) for i in range(51)]
    assert _near(_run(same)) == []


def test_a_group_has_the_same_id_whatever_order_it_is_read_in():
    copies = _copies(51)
    assert _near(_run(copies))[0]["id"] == _near(_run(list(reversed(copies))))[0]["id"]


def test_group_evidence_counts_one_notebook_with_cells_of_its_own_in_the_singular():
    items = [(f"c{i:02d}", "Notebook", f"c{i:02d}", _nb(BASE[:9]), None) for i in range(50)]
    items.append(("c50", "Notebook", "c50", _nb(BASE[:9] + ["print('own')"]), None))
    (o,) = _near(_run(items))
    assert o["evidence"][0]["text"].endswith("set aside. 1 of them also has cells of its own.")


def test_group_with_no_cells_of_their_own_names_the_cells_not_the_notebooks():
    items = [(f"c{i:02d}", "Notebook", f"c{i:02d}", _nb(BASE[:9]), None) for i in range(50)]
    items.append(("c50", "Notebook", "c50", _nb(list(reversed(BASE[:9]))), None))
    (o,) = _near(_run(items))
    assert o["evidence"][0]["text"].endswith("set aside. Some hold those cells in another order or more than once.")


def test_a_copy_missing_a_template_cell_joins_the_group_and_is_named_as_leaving_cells_out():
    items = _copies(60) + [("x", "Notebook", "x", _nb(BASE[1:9] + ["print('x1')", "print('x2')"]), None)]
    (o,) = _near(_run(items))  # x holds 8 of the 9 template cells plus 2 of its own: 8 of 10
    assert len(o["artifacts"]) == 61 and "x" in [a["item_id"] for a in o["artifacts"]]
    assert o["current"] == ("61 notebooks are copies of the same 9 code cells, though some leave a few of them "
                            "out. Their other cells differ.")
    ev = o["evidence"][0]
    assert ev["text"] == ("Each of the 61 notebooks holds at least 80% of the same 9 code cells once comments, spacing "
                          "and docstrings are set aside. 1 of them leaves some of those cells out. "
                          "All 61 also have cells of their own.")
    x = ev["detail"]["items"].index("x")
    assert ev["detail"]["only"][x] == [9, 10] and ev["detail"]["missing"][x] == 1


def test_copies_missing_different_template_cells_all_join_whatever_the_read_order():
    partial = [(f"p{k}", "Notebook", f"p{k}", _nb(BASE[:k] + BASE[k + 1:9] + [f"print('p{k}')"]), None)
               for k in range(9)]  # each misses a different template cell: 8 of 9 cells
    for items in (_copies(60) + partial, partial + list(reversed(_copies(60)))):
        (o,) = _near(_run(items))
        assert len(o["artifacts"]) == 69
        assert o["evidence"][0]["text"].split(". ")[1] == "9 of them leave some of those cells out"


def test_groups_of_partial_copies_fold_into_the_template_instead_of_their_own_findings():
    partial = [(f"p{k}{j}", "Notebook", f"p{k}{j}", _nb(BASE[:k] + BASE[k + 1:9] + [f"print('p{k}{j}')"]), None)
               for k in range(3) for j in range(3)]  # 3 groups of 3, each group missing one cell
    (o,) = _near(_run(_copies(60) + partial))
    assert len(o["artifacts"]) == 69


def test_a_copy_too_far_from_the_template_stays_out_of_the_group():
    items = _copies(60) + [("x", "Notebook", "x", _nb(BASE[2:9] + ["print('x1')", "print('x2')"]), None)]
    (o,) = _near(_run(items))  # 7 of 10 is under the share
    assert len(o["artifacts"]) == 60 and o["current"].startswith("60 notebooks share the same 9 code cells")


def test_group_evidence_counts_some_but_not_all_notebooks_with_cells_of_their_own():
    items = [(f"c{i:02d}", "Notebook", f"c{i:02d}", _nb(BASE[:9]), None) for i in range(50)]
    items += [(f"o{i}", "Notebook", f"o{i}", _nb(BASE[:9] + [f"print('own{i}')"]), None) for i in range(2)]
    (o,) = _near(_run(items))
    assert o["evidence"][0]["text"].endswith("set aside. 2 of them also have cells of their own.")
