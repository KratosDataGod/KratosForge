"""Mutation batch 618: sql_dialects.py re-scored (docs/quality/mutation/batch-618.md). The depth at which calls
named like a type are refused, where a bracket counts as typed, which refusals are final, a stop inside
sqlglot on Windows paths, and which dialects keep Spark's names."""

from __future__ import annotations

import types

import pytest
from sqlglot.errors import ParseError

from fabric_desktop import spark_sql_names, sql_dialects


def _nested(n: int) -> str:
    return "string(" * n + "1" + ")" * n


def test_thirteen_type_calls_are_refused_and_twelve_are_read():
    with pytest.raises(ParseError) as caught:
        sql_dialects.parse("SELECT " + _nested(13), read="spark")
    assert caught.value.too_deep is True
    assert len(sql_dialects.parse("SELECT " + _nested(12), read="spark")) == 1


def test_a_type_call_at_the_very_start_counts():
    with pytest.raises(ParseError) as caught:
        sql_dialects.parse(_nested(13), read="spark")
    assert caught.value.too_deep is True


def test_the_first_bracket_has_no_token_before_it():
    # the last token is a type's name, but nothing comes before the opening bracket
    assert len(sql_dialects.parse("(" + _nested(12) + ") string", read="spark")) == 1


def _raised_in(filename: str) -> Exception:
    try:
        exec(compile("raise AttributeError('inside')", filename, "exec"))
    except AttributeError as exc:
        return exc
    raise AssertionError("not raised")


def test_a_stop_inside_sqlglot_is_a_final_parse_error():
    error = sql_dialects._sqlglot_stopped(_raised_in("/site-packages/sqlglot/parser.py"))
    assert isinstance(error, ParseError) and error.final is True


def test_a_stop_inside_sqlglot_on_a_windows_path_is_a_parse_error_too(monkeypatch):
    monkeypatch.setattr(sql_dialects, "os", types.SimpleNamespace(sep="\\"))
    error = sql_dialects._sqlglot_stopped(_raised_in("C:\\Python\\Lib\\site-packages\\sqlglot\\parser.py"))
    assert isinstance(error, ParseError) and error.final is True
    own = _raised_in("C:\\KratosForge\\fabric_desktop\\sql.py")
    assert sql_dialects._sqlglot_stopped(own) is own


def test_a_missing_argument_is_final():
    with pytest.raises(ParseError) as caught:
        sql_dialects.parse("SELECT datediff('2024-02-01')", read="spark")
    assert caught.value.final is True


@pytest.mark.parametrize(("read", "kept"), [("spark", True), ("databricks", True), ("duckdb", False), (None, False)])
def test_only_spark_sql_keeps_the_names_as_written(monkeypatch, read, kept):
    seen = []
    monkeypatch.setattr(spark_sql_names, "remember", lambda statements, sql: seen.append(sql))
    sql_dialects.parse("SELECT upper('a')", read=read)
    sql_dialects.parse_one("SELECT lower('a')", read=read)
    assert seen == (["SELECT upper('a')", "SELECT lower('a')"] if kept else [])
