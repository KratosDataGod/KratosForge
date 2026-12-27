"""Semantic parity (semantic_parity.py): the input checks, L1 changes and L2 subset limits the other tests
don't reach.

- L1: an unreadable side (JSON nested too deeply, a semantic view that isn't a document, TMDL given as one
  string) is Test failed with the reason, never an exception; a hierarchy whose levels changed, a perspective
  whose members changed, and a table that became a calculation group are each Different with the change listed.
- L2: each expression outside the subset (a db-qualified column, an aggregate over two arguments, DISTINCT inside
  SUM, an aggregate over an expression, an unknown function, a subquery, COALESCE) is Unsupported with the reason,
  never Different; two DIVIDEs with different alternate results are Different."""

import logging

import pytest

from fabric_desktop import semantic_parity as sp
from test_model_ossie import _bim
from test_semantic_parity import _ossie_03
from test_semantic_parity_l2 import _l2, _measure, _model


@pytest.fixture(autouse=True)
def _quiet_converter_log():
    logging.getLogger("ossie_microsoft").disabled = True
    yield
    logging.getLogger("ossie_microsoft").disabled = False


def _changed(report):
    return {o["id"]: o["changes"] for o in report["objects"] if o["result"] == sp.DIFFERENT}


# ---- sides that can't be read


@pytest.mark.parametrize("value, kind, reason", [
    ('{"a":' * 100_000 + "1" + "}" * 100_000, None, "This JSON is nested too deeply to be a semantic model"),
    (5, "semantic_view", "A semantic view is its .yaml files or one document, not int"),
    ("table x", "tmdl", "TMDL is a folder of files: pass them as path -> text"),
])
def test_a_side_that_cant_be_read_is_test_failed_with_the_reason(value, kind, reason):
    report = sp.parity_l1(value, _bim(), left_kind=kind)
    assert report["summary"] == sp.TEST_FAILED
    assert report["error"] == f"the left side couldn't be read: ValueError: {reason}"
    assert [o["result"] for o in report["objects"]] == [sp.TEST_FAILED]


# ---- L1 changes


def test_a_hierarchy_level_on_another_column_is_different_with_both_level_lists():
    left, right = _bim(), _bim()
    right["model"]["tables"][1]["hierarchies"][0]["levels"][1]["column"] = "customer_sk"
    assert _changed(sp.parity_l1(left, right)) == {
        "table 'dim_customer' hierarchy 'Geo'":
            ["levels changed from 'country (country), city (city)' to 'country (country), city (customer_sk)'"]}


def test_perspective_members_gone_and_added_are_each_listed():
    left, right = _bim(), _bim()
    left["model"]["perspectives"] = [
        {"name": "P", "tables": [{"name": "dim_customer", "columns": [{"name": "country"}, {"name": "city"}]}]}]
    right["model"]["perspectives"] = [
        {"name": "P", "tables": [{"name": "dim_customer", "columns": [{"name": "country"}]}, {"name": "fact_sales"}]}]
    assert _changed(sp.parity_l1(left, right))["perspective 'P'"] == [
        "1 perspective member(s) gone: column 'dim_customer'[city]",
        "1 perspective member(s) added: table 'fact_sales'"]


def test_a_table_that_is_a_calculation_group_on_the_other_side_is_different():
    left, right = _bim(), _bim()
    right["model"]["tables"][1]["calculationGroup"] = {
        "calculationItems": [{"name": "x", "expression": "SELECTEDMEASURE()"}]}
    changes = _changed(sp.parity_l1(left, right))
    assert changes["table 'dim_customer'"] == ["a table on the left side, a calculation group on the right"]


def test_the_engines_row_number_column_isnt_compared():
    left, right = _bim(), _bim()
    right["model"]["tables"][0]["columns"].append({"name": "RowNumber-1", "type": "rowNumber", "dataType": "int64"})
    report = sp.parity_l1(left, right)
    assert report["summary"] == sp.COMPATIBLE
    assert not [o for o in report["objects"] if "RowNumber" in o["id"]]


def test_a_composite_ossie_primary_key_is_noted_and_no_column_is_read_as_the_key():
    doc = _ossie_03(_bim())
    doc["datasets"][1]["primary_key"] = ["customer_sk", "country"]
    report = sp.parity_l1(_bim(), doc)
    table = next(o for o in report["objects"] if o["id"] == "table 'dim_customer'")
    assert "on the right side the primary key has 2 columns; TMSL has no composite key, so no column is read as " \
           "the key" in table["notes"]
    assert _changed(report)["table 'dim_customer' column 'customer_sk'"] == [
        "the table's key on the left side, not on the right"]


# ---- L2 subset limits


def test_a_dax_window_function_is_unsupported_even_when_the_text_matches():
    m = _measure(sp.parity_l2(_model("INDEX(1)"), _model("INDEX(1)")))
    assert m["expression_result"] == sp.UNSUPPORTED
    assert "outside the L2 subset on the right side: INDEX is a window function" in m["notes"]


def test_divide_with_blank_as_its_alternate_is_the_same_as_divide_without_one():
    with_blank = _model("DIVIDE(SUM('fact_sales'[amount]), SUM('fact_sales'[amount]), BLANK())")
    without = _model("DIVIDE(SUM('fact_sales'[amount]), SUM('fact_sales'[amount]))")
    m = _measure(sp.parity_l2(with_blank, without))
    assert m["changes"] == [] and m["expression_result"] == sp.COMPATIBLE


def test_parentheses_around_a_sql_aggregate_dont_change_its_form():
    m = _l2("SUM('fact_sales'[amount])", "(SUM(amount))")
    assert m["changes"] == [] and m["expression_result"] == sp.COMPATIBLE


@pytest.mark.parametrize("sql, reason", [
    ("SUM(a.b.amount)", "a column named with its database or catalog"),
    ("COUNT(amount, amount)", "COUNT over more than one argument"),
    ("MAX(amount, customer_sk)", "MAX over more than one argument"),
    ("SUM(DISTINCT amount)", "DISTINCT inside SUM or over more than one column"),
    ("SUM(amount * 2)", "SUM over an expression, not one column"),
    ("FOO(amount)", "FOO isn't one of the subset's functions (SUM, AVG, MIN, MAX, COUNT, NULLIF)"),
    ("SUM(amount) / (SELECT 1)", "a subquery"),
    ("COALESCE(SUM(amount), 0)", "COALESCE"),
])
def test_sql_outside_the_subset_is_unsupported_with_the_reason_never_different(sql, reason):
    m = _l2("SUM('fact_sales'[amount])", sql)
    assert m["result"] == m["expression_result"] == sp.UNSUPPORTED, m
    assert m["changes"] == []
    assert m["notes"][-1] == f"outside the L2 subset on the right side: {reason}"


def test_divides_with_different_alternate_results_are_different():
    left = _model("DIVIDE(SUM('fact_sales'[amount]), SUM('fact_sales'[amount]), 1)")
    right = _model("DIVIDE(SUM('fact_sales'[amount]), SUM('fact_sales'[amount]), 2)")
    m = _measure(sp.parity_l2(left, right))
    assert m["expression_result"] == sp.DIFFERENT
    assert m["changes"] == ["on a zero divisor: DIVIDE's alternate result differs between the sides"]


def test_the_same_divide_alternate_result_on_both_sides_is_no_change():
    dax = "DIVIDE(SUM('fact_sales'[amount]), SUM('fact_sales'[amount]), 1)"
    m = _measure(sp.parity_l2(_model(dax), _model(dax)))
    assert m["changes"] == [] and m["expression_result"] != sp.DIFFERENT
