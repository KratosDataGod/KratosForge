"""Kill tests for snowpark_api.py (mutation testing batch 633).

Each test pins a finding, a name, a count or a message the module's other tests left open."""

from __future__ import annotations

import ast

from fabric_desktop import snowpark_api
from fabric_desktop.snowpark_api import check

COL = "from snowflake.snowpark.functions import col\n"


def found(code: str) -> list[tuple[int, int, str, str, str | None]]:
    return [(f["line"], f["col"], f["kind"], f["name"], f.get("family")) for f in check(code)["findings"]]


def messages(code: str) -> list[str]:
    return [f["message"] for f in check(code)["findings"]]


# ---- findings at one place

def test_two_findings_of_one_kind_at_one_place_are_both_kept_when_their_names_differ():
    assert found('session.table("a", "b", "c", "d", "e").filter(1, 2, 3, 4, 5)') == [
        (1, 1, "too_many_arguments", "table", None), (1, 1, "too_many_arguments", "filter", None)]


def test_one_family_at_one_place_is_flagged_once_by_the_first_name():
    assert found("from snowflake.snowpark.functions import ai_complete, ai_classify") == [
        (1, 1, "not_locally_checkable", "ai_complete", "cortex")]


def test_importing_a_cortex_function_by_its_full_path_is_flagged_by_its_short_name():
    assert found("import snowflake.snowpark.functions.ai_complete") == [
        (1, 1, "not_locally_checkable", "ai_complete", "cortex")]


# ---- what an expression is

def test_arithmetic_on_a_column_is_a_column_and_on_anything_else_is_nothing():
    assert found(COL + 'x = col("a") + 1\nx.nosuch()') == [(3, 1, "unknown_method", "nosuch", None)]
    assert found(COL + 'x = -col("a")\nx.nosuch()') == [(3, 1, "unknown_method", "nosuch", None)]
    assert found("x = 1 + 2\nx.nosuch()") == []


def test_a_dataframes_unknown_attribute_is_a_column_and_a_rows_is_anything():
    assert found('df = session.table("t")\ndf.amount.nosuch()') == [(2, 1, "unknown_method", "nosuch", None)]
    assert found('df = session.table("t")\nr = df.first()\nr.anything.nosuch()') == []


def test_cortex_and_stage_members_are_flagged_by_class_and_member():
    assert found('df = session.table("t")\ndf.ai.complete') == [
        (2, 1, "not_locally_checkable", "DataFrameAIFunctions.complete", "cortex")]
    assert found("f = session.file.put") == [(1, 5, "not_locally_checkable", "FileOperation.put", "stages")]


def test_a_stage_path_in_a_function_call_is_flagged_by_the_modules_short_name():
    assert found('import snowflake.snowpark.functions as F\nF.col("@stage")') == [
        (2, 1, "not_locally_checkable", "functions.col", "stages")]


# ---- calls

def test_calling_a_column_is_not_a_checked_call():
    result = check(COL + 'col("a")(1, 2, 3)')
    assert result["checked"] == 1 and result["findings"] == []


def test_only_an_unplaced_call_of_a_known_method_name_counts_as_not_placed():
    assert check("foo.filter(1)")["not_placed"] == 1
    assert check("foo.nothing_here()")["not_placed"] == 0
    assert check("filter_fn()")["not_placed"] == 0
    assert check(COL + 'col("a")(1)')["not_placed"] == 0


def test_a_functions_messages_name_it_by_its_modules_short_name_and_count_arguments():
    assert messages(COL + 'col("a", nosuch=1)') == [
        "functions.col takes no keyword nosuch in Snowpark Python 1.58.0."]
    assert messages("from snowflake.snowpark.functions import abs\nabs(1, 2)") == [
        "functions.abs takes at most 1 positional argument in Snowpark Python 1.58.0; this call gives 2."]
    assert messages("from snowflake.snowpark.functions import current_account\ncurrent_account(1)") == [
        "functions.current_account takes at most 0 positional arguments in Snowpark Python 1.58.0; this call gives 1."]


# ---- statements

def test_an_attribute_assigned_to_is_read_from_its_object():
    assert found("session.nosuch_attr.x = 1") == [(1, 1, "unknown_method", "nosuch_attr", None)]


def test_a_with_binds_its_as_name():
    assert found('with session.table("t") as df:\n    df.nosuch()') == [(2, 5, "unknown_method", "nosuch", None)]
    assert found('with session.table("t"):\n    df.nosuch()') == []


# ---- cells that can't be checked

def test_a_cell_that_cant_be_checked_counts_nothing():
    for code in ("%%sql\nselect 1", "def (:"):
        result = check(code)
        assert result["error"] and result["checked"] == 0 and result["not_placed"] == 0


def test_too_deep_for_the_parser_or_the_checker_counts_nothing(monkeypatch):
    def deep(*_a, **_k):
        raise RecursionError

    with monkeypatch.context() as m:
        m.setattr(ast, "parse", deep)
        result = check("x = 1")
    assert result["error"] == snowpark_api.TOO_DEEP and result["checked"] == 0 and result["not_placed"] == 0

    def statement(self, node):
        self.checked, self.not_placed = 5, 5
        raise RecursionError

    monkeypatch.setattr(snowpark_api._Checker, "statement", statement)
    result = check("x = 1")
    assert result["error"] == snowpark_api.TOO_DEEP and result["checked"] == 0 and result["not_placed"] == 0

