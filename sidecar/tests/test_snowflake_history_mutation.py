"""Mutation kill tests for engines/snowflake_history.py (batch 647): the documented limits at their values, the
statement's time limits, timestamps with an offset, and how a credential's value is found and its end read."""

from __future__ import annotations

from typing import Any

import pytest

from fabric_desktop.engines import snowflake_history as sh
from fabric_desktop.engines import snowflake_remote as sr
from test_snowflake_history import (  # noqa: E402 - the history tests' fake Snowflake
    FakeSnowflake, history, query)


def test_the_limits_have_their_documented_values():
    assert (sh.HOURS, sh.MAX_HOURS, sh.ROWS, sh.MAX_ROWS) == (24, 167, 100, 1000)
    assert (sh.TEXT, sh.TEXT_MAX, sh._FETCH, sh._TAIL) == (500, 2000, 4000, 256)
    assert (sh.STATEMENT_SECONDS, sh._ERROR_MAX) == (60, 300)


def test_by_default_a_day_and_a_hundred_queries_are_read_and_500_characters_shown():
    fake = FakeSnowflake([[query("q-1", text="x" * 501)]])
    out = history(fake)
    sql = fake.submitted()[0]["statement"]
    assert "DATEADD('hour', -24, CURRENT_TIMESTAMP())" in sql and "RESULT_LIMIT => 100)" in sql
    assert (out["hours"], out["limit"]) == (24, 100)
    shown = out["queries"][0]
    assert shown["text"] == "x" * 500 and shown["text_cut"] is True


@pytest.mark.parametrize("kw", [dict(hours=1, limit=1, text_chars=1), dict(hours=167, limit=1000, text_chars=2000)])
def test_each_bound_itself_is_allowed(kw):
    fake = FakeSnowflake([[query("q-1", text="ab")]])
    out = history(fake, **kw)
    assert out["hours"] == kw["hours"] and out["limit"] == kw["limit"]
    assert out["queries"][0]["text"] == "ab"[:kw["text_chars"]]


@pytest.mark.parametrize("kw", [dict(text_chars=0), dict(hours=168), dict(limit=1001), dict(text_chars=2001)])
def test_one_past_each_bound_is_refused(kw):
    fake = FakeSnowflake()
    with pytest.raises(ValueError, match="Ask for a number in that range"):
        history(fake, **kw)
    assert fake.calls == []


def test_the_statement_has_a_minute_and_is_followed_for_ninety_seconds(monkeypatch):
    seen: dict[str, Any] = {}
    real = sr.Client.statement

    def statement(self: sr.Client, sql: str, **kw: Any) -> dict[str, Any]:
        seen.update(kw)
        return real(self, sql, **kw)

    monkeypatch.setattr(sr.Client, "statement", statement)
    fake = FakeSnowflake()
    history(fake)
    assert seen["timeout"] == 60 and seen["max_wait"] == 90
    assert fake.submitted()[0]["timeout"] == 60


def test_the_answer_names_the_account():
    assert history(FakeSnowflake())["account"] == "myorg-myaccount"


def test_a_query_text_exactly_as_long_as_asked_isnt_cut():
    fake = FakeSnowflake([[query("q-1", text="y" * 40)]])
    shown = history(fake, text_chars=40)["queries"][0]
    assert shown["text"] == "y" * 40 and shown["text_cut"] is False


def test_an_error_message_is_cut_at_300_characters():
    fake = FakeSnowflake([[query("q-1", status="FAILED_WITH_ERROR", ERROR_MESSAGE="e" * 400)]])
    error = history(fake)["queries"][0]["error"]
    assert len(error) == 300 and error.startswith("e" * 290)


def test_each_short_field_is_cut_at_its_own_length():
    fake = FakeSnowflake([[query("i" * 65, status="S" * 41, QUERY_TYPE="T" * 61, ERROR_CODE="9" * 13,
                                 WAREHOUSE_SIZE="Z" * 41, START_TIME="not a time " + "w" * 40)]])
    q = history(fake)["queries"][0]
    assert q["query_id"] == "i" * 63 + "…"
    assert q["status"] == "s" * 39 + "…"
    assert q["query_type"] == "T" * 59 + "…"
    assert q["error_code"] == "9" * 11 + "…"
    assert q["warehouse_size"] == "Z" * 39 + "…"
    assert len(q["started"]) == 40 and q["started"].startswith("not a time w")
    fake = FakeSnowflake([[query("i" * 64, status="S" * 40, QUERY_TYPE="T" * 60, ERROR_CODE="9" * 12,
                                 WAREHOUSE_SIZE="Z" * 40)]])
    q = history(fake)["queries"][0]
    assert (q["query_id"], q["status"], q["query_type"], q["error_code"], q["warehouse_size"]) == (
        "i" * 64, "s" * 40, "T" * 60, "9" * 12, "Z" * 40)


def test_a_time_that_cant_be_read_is_shown_as_text_and_a_timestamp_tz_offset_is_ignored():
    assert sh._when("soon") == "soon"
    assert sh._when("") == "" and sh._when(None) == ""
    assert sh._when("1616173619.000000000 1440") == "2021-03-19T17:06:59.000Z"


def test_only_the_last_256_characters_of_a_text_at_snowflakes_cut_are_dropped():
    assert sh._untailed("a" * 4000) == "a" * 3744
    assert sh._untailed("a" * 3999) == "a" * 3999


def test_spaces_and_comments_are_passed_over():
    assert sh._past_gap("  /* c */ -- d\n x", 0) == 16
    assert sh._past_gap("x", 0) == 0


def test_a_bracket_closes_at_its_own_close_with_brackets_inside():
    assert sh._closed("a (b) c) d", 0) == 8
    assert sh._closed("'('))", 0) == 4


@pytest.mark.parametrize(("text", "end"), [
    ("bare 'next'", 4),          # a bare word is not a literal, so a literal after it isn't part of it
    ("(x) 'next'", 3),           # nor is a bracket
    ("f(x) 'next'", 4),          # nor a call
    ("'a' 'b' c", 7),            # a literal after a literal is
    ("abc", 3),
    (";", 0),                    # nothing there
    ("", 0),
])
def test_where_a_value_ends(text, end):
    assert sh._value_end(text, 0) == end


def test_a_bare_value_is_one_item():
    assert sh._item("bare1 x", 0) == (5, False)
    assert sh._item("; x", 0) is None


def test_a_bare_credential_value_goes_even_where_generic_redaction_misses_it():
    sql = "SET pw = bareVal9 ; SELECT 1"  # pragma: allowlist secret
    assert sh._cut(sql, 2000)[0] == "SET pw = '[removed]' ; SELECT 1"


@pytest.mark.parametrize("sql", ["ALTER USER u SET PASSWORD = ", "SET pw = ;", "SET (a, pw) = "])
def test_a_credential_name_with_no_value_after_it_is_left_as_it_is(sql):
    assert sh._cut(sql, 2000)[0] == sql


def test_a_call_inside_a_call_is_removed_whole():
    sql = "CREATE USER u PASSWORD = CONCAT(UPPER('a'), 'tailVal18') DEFAULT_ROLE=r"  # pragma: allowlist secret
    assert sh._cut(sql, 2000)[0] == "CREATE USER u PASSWORD = '[removed]' DEFAULT_ROLE=r"
