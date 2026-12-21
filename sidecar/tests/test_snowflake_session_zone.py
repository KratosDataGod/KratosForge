"""TIMESTAMP_LTZ and the clock in a Snowflake SQL cell on this PC (WR-328): text with an offset after a space,
a TIMESTAMP_LTZ cast to TIME, and SYSDATE, which is UTC whatever the session's zone."""

from __future__ import annotations

import datetime as dt

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf


def _value(code):
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    con = duckdb.connect()
    for statement in translation.statements:
        row = con.execute(statement.duckdb_sql).fetchone()
    return row[0]


@pytest.mark.parametrize("text, zone, hour", [
    ("2024-01-02 16:00:00 +00:00", "America/Los_Angeles", 8),
    ("2024-01-02 16:00:00 +0000", "America/Los_Angeles", 8),
    ("2024-01-02 16:00:00 -08:00", "UTC", 0),
    ("2024-01-02 16:00:00 +05:30", "UTC", 10),
    ("2024-01-02 16:00:00", "America/New_York", 16),
])
def test_ltz_text_with_an_offset_after_a_space_keeps_its_instant(text, zone, hour):
    for function in ("to_timestamp_ltz", "try_to_timestamp_ltz"):
        assert _value(f"ALTER SESSION SET TIMEZONE = '{zone}'; SELECT hour({function}('{text}'))") == hour
    assert _value(f"ALTER SESSION SET TIMEZONE = '{zone}'; SELECT hour('{text}'::TIMESTAMP_LTZ)") == hour


def test_only_an_offset_after_a_space_is_rewritten():
    assert "'2024-01-02 16:00:00'" in sf.translate("SELECT to_timestamp_ltz('2024-01-02 16:00:00')").duckdb_sql
    assert "'2024-01-02 16:00:00+00:00'" in sf.translate(
        "SELECT to_timestamp_ltz('2024-01-02 16:00:00 +00:00')").duckdb_sql


@pytest.mark.parametrize("offset", ["+99:99", "+15:00", "-1500", "+05:60", "+0099"])
def test_an_offset_out_of_range_is_left_as_written(offset):
    """Without the space DuckDB would read +99:99 as a shift of days and give a value; left as written it stops,
    and a TRY_ gives NULL, as before WR-328."""
    text = f"2024-01-02 16:00:00 {offset}"
    assert f"'{text}'" in sf.translate(f"SELECT to_timestamp_ltz('{text}')").duckdb_sql
    assert _value(f"SELECT try_to_timestamp_ltz('{text}')") is None
    for code in (f"SELECT to_timestamp_ltz('{text}')", f"SELECT '{text}'::TIMESTAMP_LTZ"):
        with pytest.raises(duckdb.Error, match="TimeZone"):
            _value(code)


@pytest.mark.parametrize("offset, hour", [("+14:00", 2), ("-14:00", 6), ("+14:59", 1), ("-0000", 16)])
def test_an_offset_at_the_edge_of_the_range_is_read(offset, hour):
    assert _value(f"ALTER SESSION SET TIMEZONE = 'UTC'; SELECT hour(to_timestamp_ltz('2024-01-02 16:00:00 {offset}'))") \
        == hour


@pytest.mark.parametrize("code, want", [
    ("ALTER SESSION SET TIMEZONE = 'Asia/Tokyo'; SELECT to_timestamp_ltz('2024-01-02 16:00:00 +00:00')::TIME",
     dt.time(1, 0)),
    ("ALTER SESSION SET TIMEZONE = 'Asia/Tokyo'; SELECT try_to_timestamp_ltz('2024-01-02 16:00:00')::TIME",
     dt.time(16, 0)),
    ("ALTER SESSION SET TIMEZONE = 'Asia/Tokyo'; SELECT current_timestamp()::TIME = current_time()", True),
    ("SELECT try_to_timestamp_ltz('Invalid')::TIME", None),
])
def test_a_timestamp_ltz_cast_to_time_is_its_wall_time_in_the_session_zone(code, want):
    assert _value(code) == want


def test_sysdate_is_utc_and_not_labelled():
    translation = sf.translate("SELECT sysdate()")
    assert [n.id for s in translation.statements for n in s.notes] == []
    assert _value("ALTER SESSION SET TIMEZONE = 'Asia/Tokyo'; "
                  "SELECT sysdate() = convert_timezone('UTC', current_timestamp())::TIMESTAMP_NTZ")
    assert [n.id for s in sf.translate("SELECT current_timestamp()").statements for n in s.notes] == ["SFD-004"]
