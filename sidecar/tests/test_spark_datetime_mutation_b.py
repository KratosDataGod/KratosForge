"""spark_datetime.py: behavior that mutation batch 545 (a re-score with --kinds all) showed no test checked:
a zone read as a fixed offset, the zone's short name, a year past its letters, and reading text: the
fraction's S letters, the shape the text must match, and the refusals. Runs on DuckDB in memory."""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop import spark_datetime as sd
from tests.test_spark_datetime_mutation import fmt


@pytest.mark.parametrize("zone, seconds", [
    ("Z", 0), ("+05", 18000), ("+5:30", 19800), ("+05:30", 19800), ("+0530", 19800), ("+05:30:15", 19815),
    ("+053015", 19815), ("-08:00", -28800), ("GMT+2", 7200), ("UTC-05:30", -19800), ("+05:59", 21540),
    ("+05:00:59", 18059), ("+18:00", 64800), ("-18:00", -64800)])
def test_a_fixed_offset_is_read_to_the_second(zone, seconds):
    assert sd.fixed_offset(zone) == seconds


@pytest.mark.parametrize("zone", ["+05:60", "+05:00:60", "+18:00:01", "+18:01", "+19", "Europe/Paris", "GMT+", ""])
def test_what_isnt_a_fixed_offset_is_none(zone):
    assert sd.fixed_offset(zone) is None


def test_the_zones_short_name_is_utc_in_utc():
    assert fmt("z") == "UTC"
    assert fmt("yyyy z") == "2026 UTC"


def test_a_year_with_more_digits_than_its_letters_starts_with_a_plus():
    assert fmt("yyyy", at="9999-12-31 00:00:00+00") == "9999"
    assert fmt("yyyy", at="10000-01-01 00:00:00+00") == "+10000"
    assert "YEAR(local) > 9999" in sd._letter("yyyy")
    assert "YEAR(local) > 99999" in sd._letter("yyyyy")


def test_a_hundred_letters_stop_as_spark_does():
    with pytest.raises(ValueError, match="Spark stops on it too"):
        sd.tokens("d" * 100)


# ---- reading text

def test_up_to_six_s_letters_read_as_microseconds_and_more_as_nanoseconds():
    assert "%f" in sd.parse_format("HH:mm:ss.SSS", "to_timestamp")[0]
    assert "%f" in sd.parse_format("HH:mm:ss.SSSSSS", "to_timestamp")[0]
    assert "%n" in sd.parse_format("HH:mm:ss.SSSSSSS", "to_timestamp")[0]
    assert "%n" in sd.parse_format("HH:mm:ss.SSSSSSSSS", "to_timestamp")[0]


def test_reading_is_lenient_unless_asked_to_be_strict():
    assert "TRY_STRPTIME" in sd.parse_sql("yyyy-MM-dd", "to_date")
    assert "TRY_STRPTIME" not in sd.parse_sql("yyyy-MM-dd", "to_date", strict=True)
    lenient = sd.parse_sql("HH:mm:ss.SSS", "to_timestamp")
    assert "ELSE NULL END" in lenient and "more digits of a second" not in lenient
    assert "more digits of a second" in sd.parse_sql("HH:mm:ss.SSS", "to_timestamp", strict=True)


def _read(pattern: str, text: str, strict: bool = False):
    """The SQL as the app runs it: written by its DuckDB dialect, whose lambdas DuckDB 2 reads too."""
    import sqlglot

    from fabric_desktop.sql import KfDuckDB

    con = duckdb.connect()
    try:
        con.execute("SET TimeZone = 'UTC'")
        query = f"SELECT CAST({sd.parse_sql(pattern, 'to_timestamp', strict)} AS VARCHAR) FROM (SELECT ? AS fj_arg0)"
        return con.execute(sqlglot.transpile(query, read=KfDuckDB, write=KfDuckDB)[0], [text]).fetchone()[0]
    finally:
        con.close()


def test_more_digits_of_a_second_than_s_letters_is_null_or_stops_when_strict():
    assert _read("HH:mm:ss.SSS", "01:02:03.123") == "1970-01-01 01:02:03.123+00"
    assert _read("HH:mm:ss.SSS", "01:02:03.123456") is None
    with pytest.raises(duckdb.Error, match="more digits of a second"):
        _read("HH:mm:ss.SSS", "01:02:03.123456", strict=True)


def test_more_than_six_s_letters_with_an_offset_are_refused_by_name():
    with pytest.raises(ValueError, match="can't read 'SSSSSSS' in a pattern on this PC.*more than six S letters"):
        sd.parse_sql("yyyy-MM-dd HH:mm:ss.SSSSSSSX", "to_timestamp")


def test_the_text_must_match_the_fraction_shape_only_with_a_run_of_s_other_than_six():
    assert sd._fraction_shape("yyyy-MM-dd HH:mm:ss.SSSSSS") is None
    assert sd._fraction_shape("yyyy-MM-dd") is None
    assert sd._fraction_shape("ss.SSS") == "[0-9]+[.][0-9]{1,3}"
    assert sd._fraction_shape("SSS SSSSSS") == "[0-9]{1,3}[ ][0-9]{1,6}"
    assert sd._fraction_shape("d MM MMM ss.SSSSSSS") == "[0-9]+[ ][0-9]+[ ]\\pL+[ ][0-9]+[.][0-9]{1,7}"
    assert sd._fraction_shape("ss.SX") == "[0-9]+[.][0-9]{1,1}(Z|[+-][0-9:]+)"
    assert sd._fraction_shape("ss.SS VV") == "[0-9]+[.][0-9]{1,2}[ ][A-Za-z_/+-][A-Za-z0-9_/+-]*"
    assert sd._fraction_shape("ss.SS a") == "[0-9]+[.][0-9]{1,2}[ ]\\pL+"
