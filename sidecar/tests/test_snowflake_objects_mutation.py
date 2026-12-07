"""Mutation kill tests for engines/snowflake_objects.py (batch 650): the limits at their values, how text is cut,
how later result partitions are read, a column's nullability, and the names a row falls back to."""

from __future__ import annotations

from typing import Any

import pytest

from fabric_desktop import redact
from fabric_desktop.engines import snowflake_objects as so
from fabric_desktop.engines import snowflake_remote as sr
from test_snowflake_objects import (  # noqa: E402 - the object tests' fake Snowflake
    DBS, FakeSnowflake, answer, browser, names, show)


class Partitions:
    """A client whose later partitions are ``pages``; records which it was asked for."""

    def __init__(self, pages: dict[int, Any]):
        self.pages, self.asked = pages, []

    def partition(self, handle: str, i: int) -> dict[str, Any]:
        self.asked.append(i)
        return {"data": self.pages[i]}


def meta(parts: int) -> dict[str, Any]:
    return {"rowType": [{"name": "name"}], "partitionInfo": [{"rowCount": 1}] * parts}


def test_the_limits_have_their_documented_values():
    assert (so.PAGE, so.MAX_PAGE, so.SHOW_LIMIT, so.MAX_PARTITIONS, so._TEXT_MAX) == (200, 1000, 10_000, 100, 300)


@pytest.mark.parametrize("limit", [1, 1000])
def test_each_end_of_the_page_size_is_allowed(limit):
    page = browser(FakeSnowflake({"SHOW DATABASES": show(DBS)})).databases(limit=limit)
    assert page["limit"] == limit and len(page["items"]) == min(limit, len(DBS))


def test_a_hundred_partitions_are_read():
    client = Partitions({i: [[f"X{i}"]] for i in range(1, 100)})
    got = so.read_rows(client, {"resultSetMetaData": meta(100), "data": [["X0"]], "statementHandle": "h"}, 1000)
    assert len(got) == 100 and got[-1] == {"name": "X99"}


def test_a_partition_with_no_rows_where_they_belong_is_an_error():
    client = Partitions({1: None})
    with pytest.raises(sr.SnowflakeError, match="no rows where they belong"):
        so.read_rows(client, {"resultSetMetaData": meta(2), "data": [["A"]], "statementHandle": "h"}, 10)


def test_later_partitions_arent_read_once_the_cap_is_reached():
    client = Partitions({1: [["C"]]})
    got = so.read_rows(client, {"resultSetMetaData": meta(2), "data": [["A"], ["B"]], "statementHandle": "h"}, 2)
    assert got == [{"name": "A"}, {"name": "B"}] and client.asked == []


def test_text_is_cut_at_300_characters_with_an_ellipsis_and_kept_whole_at_the_limit():
    assert so._text("a" * 300) == "a" * 300
    assert so._text("a" * 301) == "a" * 299 + "…"
    assert so._text("abcdef", 4) == "abc…"
    assert so._text("abcd", 4) == "abcd"


def test_a_name_in_a_message_is_one_line_of_at_most_120_characters():
    name = "n" * 200
    assert so._named(name) == redact.one_line(name, 120) and len(so._named(name)) <= 120


@pytest.mark.parametrize(("row", "nullable"), [
    ({"data_type": '{"type": "TEXT", "nullable": true}', "null?": "N"}, True),    # the JSON says, not null?
    ({"data_type": '{"type": "TEXT", "nullable": false}', "null?": "Y"}, False),
    ({"data_type": '{"type": "TEXT"}', "null?": "Y"}, True),                      # no JSON answer: null?
    ({"data_type": '{"type": "TEXT"}', "null?": "true"}, True),
    ({"data_type": '{"type": "TEXT"}', "null?": "N"}, False),
    ({"data_type": '{"type": "TEXT"}'}, False),
])
def test_a_columns_nullability(row, nullable):
    assert so._column({"column_name": "C"} | row)["nullable"] is nullable


def _fallback_fake() -> FakeSnowflake:
    return FakeSnowflake({
        "SHOW DATABASES LIKE": names("SALES"), "SHOW SCHEMAS LIKE": names("RAW"),
        "SHOW SCHEMAS IN": answer(["name"], [["PUBLIC"]]),
        "SHOW TABLES IN": answer(["name"], [["T"]]),
        "SHOW VIEWS IN": answer(["name", "is_secure", "is_materialized"],
                                [["V1", "false", "true"], ["V2", "true", "false"], ["V3", None, None]]),
    })


def test_rows_with_no_database_or_schema_name_fall_back_to_the_ones_asked_for():
    b = browser(_fallback_fake())
    [schema] = b.schemas("SALES")["items"]
    assert schema["database"] == "SALES"
    [table] = b.tables("SALES", "RAW")["items"]
    assert (table["database"], table["schema"]) == ("SALES", "RAW")
    views = b.views("SALES", "RAW")["items"]
    assert all((v["database"], v["schema"]) == ("SALES", "RAW") for v in views)


def test_a_view_says_whether_it_is_secure_and_materialized():
    views = browser(_fallback_fake()).views("SALES", "RAW")["items"]
    assert [(v["name"], v["secure"], v["materialized"]) for v in views] == [
        ("V1", False, True), ("V2", True, False), ("V3", False, False)]
