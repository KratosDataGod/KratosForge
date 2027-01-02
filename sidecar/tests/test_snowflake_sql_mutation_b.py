"""Mutation batch 576 (docs/quality/mutation/batch-576.md): snowflake_sql.py paths the re-score showed no test in
its set checked. Each expected value is what Snowflake gives, or the refusal this PC gives where it can't."""

from __future__ import annotations

from decimal import Decimal

import duckdb
import pytest
import sqlglot

from fabric_desktop import snowflake_sql as sf


def _run(code, setup=()):
    t = sf.translate(code)
    assert t.runnable, t.first_refusal()
    con = duckdb.connect()
    try:
        for s in setup:
            con.execute(s)
        return con.execute(t.duckdb_sql).fetchall()
    finally:
        con.close()


def _notes(code):
    return [n.id for s in sf.translate(code).statements for n in s.notes]


def test_another_error_message_is_given_back_as_it_is():
    assert sf.column_error("Catalog Error: Table with name t does not exist!") == (
        "Catalog Error: Table with name t does not exist!")


def test_sums_and_products_of_written_numbers_are_written_numbers():
    for text, written in (("1 + 2", True), ("(1 - 2) * 3", True), ("4 / -2", True), ("1 + c", False), ("'1' + 2", False)):
        assert sf._written_number(sqlglot.parse_one(text, read="snowflake")) is written, text


def test_text_with_nanoseconds_cast_to_a_timestamp_of_nine_digits_is_refused():
    assert "SFN-033" in _notes("select cast('2026-01-02 03:04:05.123456789' as timestamp_ntz(9))")
    assert "SFN-033" in _notes("select cast('2026-01-02 03:04:05.123456789' as timestamp_ntz)")
    assert "SFN-033" not in _notes("select cast('2026-01-02 03:04:05.123456789' as timestamp_ntz(6))")


def test_dateadd_by_nanoseconds_that_arent_whole_microseconds_is_refused():
    assert "SFN-033" in _notes("select dateadd(nanosecond, 1, '2026-01-02'::timestamp_ntz)")
    assert "SFN-033" not in _notes("select dateadd(nanosecond, 1000, '2026-01-02'::timestamp_ntz)")


def test_a_timestamp_cast_to_text_is_in_snowflakes_output_format():
    assert _run("select cast(cast('2026-01-02 03:04:05' as timestamp_ntz) as varchar), "
                "to_varchar(cast('2026-01-02 03:04:05' as timestamp_ntz))") == [
        ("2026-01-02 03:04:05.000", "2026-01-02 03:04:05.000")]


def test_a_number_format_without_a_point_has_none():
    assert _run("select to_char(12, '999'), to_char(12.5, '99.9')") == [("  12", " 12.5")]


def test_a_number_format_may_have_38_digit_places_and_no_more():
    assert _run("select to_char(1, '" + "9" * 38 + "')") == [(" " * 38 + "1",)]
    with pytest.raises(AssertionError, match="has more than 38 digit places"):
        _run("select to_char(1, '" + "9" * 39 + "')")


_TZ_TABLE = "CREATE OR REPLACE TABLE ts_test(ts TIMESTAMP_TZ); ALTER SESSION SET TIMEZONE = 'America/Los_Angeles'; "


@pytest.mark.parametrize("write, notes", [
    ("INSERT INTO ts_test SELECT * FROM (SELECT '2024-01-01 16:00:00')", ["SFD-002"]),  # its columns by place
    ("INSERT INTO ts_test SELECT '2024-01-01 16:00:00'", []),
])
def test_a_star_written_to_a_timestamp_tz_column_keeps_the_offset_label(write, notes):
    assert [n.id for n in sf.translate(_TZ_TABLE + write).statements[-1].notes] == notes


def test_a_cast_to_timestamp_tz_is_checked_for_its_offset_so_carries_no_label():
    assert _notes("select '2024-01-02T16:00:00+00:00'::timestamp_tz, try_cast('2024-01-02' as timestamp_tz)") == []


def test_only_a_table_made_with_its_columns_written_is_tracked():
    t = sf.translate("CREATE TABLE a (x INT); CREATE TABLE b AS SELECT 1 AS y; CREATE TABLE c (z TIMESTAMP_TZ)")
    assert dict(t.tables) == {("main", "a"): (("x", "NUMBER(38,0)"),), ("main", "c"): (("z", "TIMESTAMP_TZ"),)}


def test_a_column_called_default_written_to_a_timestamp_tz_column_keeps_the_label():
    t = sf.translate(_TZ_TABLE + 'CREATE TABLE src ("DEFAULT" TIMESTAMP_TZ); INSERT INTO ts_test SELECT "DEFAULT" FROM src')
    assert [n.id for n in t.statements[-1].notes] == ["SFD-002"]


def test_a_position_inside_a_call_is_not_named_like_a_column():
    assert _run("select concat($1, $2), $1 from (select 'a' as a, 'b' as b)") == [("ab", "a")]


def test_a_temporary_table_hides_one_of_the_same_name_in_the_session():
    con = duckdb.connect()
    try:
        con.execute("CREATE TABLE t (a INTEGER); CREATE TEMP TABLE t (b TIMESTAMPTZ); CREATE TABLE u (c INTEGER)")
        assert sf.session_tables(con) == {("main", "t"): (("b", "ZONED"),), ("main", "u"): (("c", "NUMBER(38,0)"),)}
    finally:
        con.close()


def test_a_bracket_inside_a_character_class_is_one_of_its_characters():
    assert _run("select regexp_like('b', '[ab(?=c]'), regexp_like('(', '[ab(?=c]'), regexp_like('x', '[ab(?=c]')") == [
        (True, True, False)]


def test_a_bracket_first_in_a_class_is_one_of_its_characters():
    assert _run("select regexp_like('?', '[](?=x)]'), regexp_like('a', '[](?=x)]')") == [(True, False)]
    assert _run("select regexp_like('a', '[^](?=x)]'), regexp_like(']', '[^](?=x)]')") == [(True, False)]


def test_try_to_timestamp_tz_of_a_column_gives_null_for_bad_text_and_to_timestamp_tz_stops():
    assert _run("select try_to_timestamp_tz(s) from (select 'not a time' as s)") == [(None,)]
    with pytest.raises(duckdb.ConversionException):
        _run("select to_timestamp_tz(s) from (select 'not a time' as s)")


def test_flatten_follows_a_path_of_names():
    assert _run("select f.value from table(flatten(input => parse_json('{\"a\": {\"b\": [1, 2]}}'), path => 'a.b')) f") \
        == [("1",), ("2",)]


def test_a_division_rounds_its_last_digit_half_away_from_zero():
    assert _run("select 2/3, -2/3, 1/3, cast(2 as number(10, 0)) / cast(3 as number(10, 0))") == [
        (Decimal("0.666667"), Decimal("-0.666667"), Decimal("0.333333"), Decimal("0.666667"))]
