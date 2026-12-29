"""Mutation tests for the metric registry (metric_registry.py, OSSIE-008a): the cut of free text, the
text-only fold, the keys and evidence two rows are compared by, and the report's counts."""

from __future__ import annotations

import pytest
import yaml

from fabric_desktop import metric_registry as mr
from tests import ossie_corpus as oc

from test_metric_registry import _bim, _set  # noqa: E402 - the registry tests' model


def test_free_text_is_cut_at_eighty_characters() -> None:
    assert mr.MAX_TEXT == 80
    assert mr._cut("x" * 80) == "x" * 80
    assert mr._cut("x" * 81) == "x" * 77 + "... (81 characters)"
    assert mr._cut(12345) == "12345"


@pytest.mark.parametrize(("text", "folded"), [("a +b", "a+b"), ("a_b c", "a_b c"), ("SUM( x )", "sum(x)"),
                                               ("a  b", "a b"), ("a_ b", "a_b")])
def test_spacing_is_kept_only_between_two_words(text: str, folded: str) -> None:
    assert mr._folded(text) == folded


def test_a_text_key_names_its_dialect() -> None:
    assert mr._key(mr.TEXT_ONLY, "DAX", "x") != mr._key(mr.TEXT_ONLY, None, "x")
    assert mr._key(mr.TEXT_ONLY, None, "x") == mr._key(mr.TEXT_ONLY, "", "x")


def test_an_ossie_model_that_isnt_an_object_has_no_metrics() -> None:
    assert mr._native_raw("text") == {}
    assert mr._native_raw({"semantic_model": [5]}) == {}
    assert mr._native_raw({"semantic_model": []}) == {}


def test_the_first_model_of_a_list_is_read() -> None:
    model = {"metrics": [{"name": "m", "expression": "1"}]}
    assert mr._native_raw({"semantic_model": [model]}) == {(None, "m"): model["metrics"][0]}


def test_a_measure_with_no_expression_says_so() -> None:
    rows = mr.metrics({"s": _set(_bim(), "blank", None)})
    row = next(r for r in rows if r["name"] == "blank")
    assert row["basis"] == mr.NO_EXPRESSION and row["l2_reason"] == "no expression"


def test_evidence_is_text_only_when_either_side_has_no_l2_form() -> None:
    a = {"expression_chars": 5, "_form": None, "source": "a", "table": None}
    b = {"expression_chars": 5, "_form": ("col", "t", "c"), "source": "b", "table": None}
    assert mr._evidence(a, b) == [mr.TEXT_DIFFERS] and mr._evidence(b, a) == [mr.TEXT_DIFFERS]


def test_a_divides_withheld_alternate_keeps_what_follows_it() -> None:
    form = ("div", "n", "d", "ALT:7", "after")
    out = mr._alternate_withheld(form)
    assert out[:3] == form[:3] and out[3].startswith("ALT:") and out[3] != "ALT:7" and out[4:] == ("after",)
    assert len(out) == len(form)


def test_the_governed_count_counts_governed_rows() -> None:
    rows = mr.metrics({"sales": _bim()}, governed=[("sales", "orders", "total amount")])
    counts = mr.conflicts(rows)["counts"]
    assert counts["governed"] == 1 and counts["metrics"] == 3


def test_an_ossie_metric_with_no_expression_keeps_the_readers_reason() -> None:
    doc = yaml.safe_load((oc.CORPUS / "versions" / "v03_star.yaml").read_text(encoding="utf-8"))
    doc["metrics"] += [{"name": "py", "expression": {"dialects": [{"dialect": "PYTHON", "expression": "x"}]}},
                       {"name": "none"}]
    rows = {r["name"]: r for r in mr.metrics({"v": yaml.safe_dump(doc)}, kinds={"v": "ossie"})}
    assert rows["py"]["basis"] == rows["none"]["basis"] == mr.NO_EXPRESSION
    assert rows["py"]["l2_reason"] == "no DAX or SQL expression the converter reads (dialects: PYTHON)"
    assert rows["none"]["l2_reason"] == "no DAX or SQL expression the converter reads"
