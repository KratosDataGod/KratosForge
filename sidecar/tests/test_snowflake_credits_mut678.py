"""Mutation batch 678: Snowflake warehouse credits (SF-006). The defaults and bounds, blank and over-long
figures, how a refusal is recognised, and what the result carries. Against the fake SQL API of
test_snowflake_credits, or a stub client; nothing reaches a network or an account."""

from __future__ import annotations

from typing import Any

import pytest

from fabric_desktop.engines import snowflake_credits as sc
from fabric_desktop.engines import snowflake_remote as sr

from test_snowflake_credits import CONN, DENIED, FakeSnowflake, credits, day, ok


def test_the_defaults_are_seven_days_and_500_rows():
    sql = sc.statement()
    assert "DATEADD('day', -6, " in sql and sql.endswith("LIMIT 501")
    plan = sc.confirm(CONN)
    assert plan["days"] == 7 and plan["limit"] == 500


@pytest.mark.parametrize("days, limit", [(1, 1), (31, 5000)])
def test_the_ends_of_each_range_are_allowed(days, limit):
    plan = sc.confirm(CONN, days=days, limit=limit)
    assert plan["days"] == days and plan["limit"] == limit
    assert plan["statement"].endswith(f"LIMIT {limit + 1}")


def test_5001_rows_is_refused():
    with pytest.raises(ValueError, match="number of rows is 1 to 5,000"):
        sc.statement(limit=5001)


def test_the_statement_waits_two_minutes_and_is_followed_thirty_seconds_more(monkeypatch):
    seen: dict[str, Any] = {}

    class Stub:
        def statement(self, sql: str, **kw: Any) -> dict[str, Any]:
            seen.update(kw)
            return {}

    monkeypatch.setattr(sc, "read_rows", lambda client, answer, n: [])
    out = sc.warehouse_credits(CONN, ok(), client=Stub())  # type: ignore[arg-type]
    assert seen == {"role": "ANALYST", "warehouse": "DEV_WH", "timeout": 120, "max_wait": 150}
    assert out["rows"] == [] and out["totals"] == {"credits": 0.0, "credits_compute": 0.0, "credits_cloud_services": 0.0}


def test_the_submitted_statement_carries_the_two_minute_timeout():
    fake = FakeSnowflake()
    credits(fake)
    [body] = fake.submitted()
    assert body["timeout"] == 120


@pytest.mark.parametrize("blank", [None, ""])
def test_a_blank_figure_counts_as_zero_credits_not_a_dropped_row(blank):
    fake = FakeSnowflake([[["2026-11-21", "DEV_WH", "1.5", blank, "1.5"]]])
    out = credits(fake)
    assert out["dropped"] == 0
    assert out["rows"] == [{"date": "2026-11-21", "warehouse": "DEV_WH", "credits": 1.5, "credits_compute": 1.5,
                            "credits_cloud_services": 0.0}]


def test_figures_are_rounded_to_six_places():
    out = credits(FakeSnowflake([[day("2026-11-21", "DEV_WH", "0.1234567", "0", "0.1234567")]]))
    assert out["rows"][0]["credits"] == 0.123457 and out["totals"]["credits_compute"] == 0.123457


def test_a_day_is_cut_to_ten_characters():
    out = credits(FakeSnowflake([[day("2026-11-21X", "DEV_WH", "1", "0")]]))
    assert out["rows"][0]["date"] == "2026-11-2…"


def test_exactly_the_limit_of_rows_isnt_more():
    out = credits(FakeSnowflake(), limit=3)
    assert len(out["rows"]) == 3 and out["more"] is False and "Only the newest" not in out["note"]


def test_the_result_names_the_account():
    assert credits(FakeSnowflake())["account"] == "myorg-myaccount"


@pytest.mark.parametrize("code, message", [
    # recognised by Snowflake's code alone, with no "not authorized" in the text
    ("002003", "SQL compilation error: Schema 'SNOWFLAKE.ACCOUNT_USAGE' does not exist."),
    # recognised by the text alone, under a code that isn't one of the two
    ("000001", "Schema 'SNOWFLAKE.ACCOUNT_USAGE' does not exist or not authorized."),
    ("000001", "Insufficient privileges to operate on schema 'ACCOUNT_USAGE'"),
])
def test_a_refusal_is_recognised_by_its_code_or_by_its_words(code, message):
    with pytest.raises(sc.AccountUsageDenied) as err:
        credits(FakeSnowflake(fail=(code, message)))
    assert err.value.code == code


def test_an_unrecognised_code_and_words_naming_account_usage_stays_as_it_was():
    with pytest.raises(sr.SnowflakeError) as err:
        credits(FakeSnowflake(fail=("000001", "Schema 'SNOWFLAKE.ACCOUNT_USAGE' is being rebuilt.")))
    assert not isinstance(err.value, sc.AccountUsageDenied)


def test_a_long_role_is_cut_to_120_characters_in_the_refusal():
    role = "R" * 130
    with pytest.raises(sc.AccountUsageDenied) as err:
        credits(FakeSnowflake(fail=("002003", DENIED)), conn=CONN | {"role": role})
    cut = "R" * 119 + "…"
    text = str(err.value)
    assert text.startswith(f"Role {cut} can't read") and f"to role {cut}, then" in text
