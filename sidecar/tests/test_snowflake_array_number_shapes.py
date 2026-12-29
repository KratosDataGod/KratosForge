"""WR-1079: an array written with whole and fractional numbers side by side keeps each as written.

A DuckDB list holds one type, so ARRAY_CONSTRUCT(1, 2.5) made 1 a DECIMAL and it read back as 1.0
(ARRAY_TO_STRING gave '1.0,2.5'). Snowflake keeps each element as written, so the array is a list of
VARIANT values, as one with text and numbers is (SFX-075)."""

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf


def _one(sql: str):
    report = sf.translate(sql).statements[0]
    assert report.verdict == "translated", report
    return duckdb.sql(report.duckdb_sql).fetchall()[0][0]


@pytest.mark.parametrize(("sql", "expected"), [
    ("SELECT ARRAY_TO_STRING(ARRAY_CONSTRUCT(1, 2.5), ',')", "1,2.5"),
    ("SELECT ARRAY_TO_STRING(ARRAY_CONSTRUCT(-1, 2.5, 3), ',')", "-1,2.5,3"),
    ("SELECT ARRAY_CONSTRUCT(1, 2.5)::STRING", "[1,2.5]"),
    ("SELECT TO_JSON(ARRAY_CONSTRUCT(1.50, 2))", "[1.5,2]"),
    ("SELECT ARRAY_SIZE(ARRAY_CONSTRUCT(1, 2.5))", 2),
    ("SELECT ARRAY_CONTAINS(1::VARIANT, ARRAY_CONSTRUCT(1, 2.5))", True),
    ("SELECT ARRAY_TO_STRING(ARRAY_CONSTRUCT(1, 2), ',')", "1,2"),
])
def test_whole_and_fractional_numbers_keep_their_text(sql, expected):
    assert _one(sql) == expected


def test_only_whole_numbers_stay_a_plain_list():
    report = sf.translate("SELECT ARRAY_CONSTRUCT(1, 2, 3)").statements[0]
    assert "VARIANT" not in report.duckdb_sql


def test_number_shape():
    from sqlglot import exp
    assert sf._number_shape(exp.Literal.number(1)) == "whole"
    assert sf._number_shape(exp.Literal.number("2.5")) == "fraction"
    assert sf._number_shape(exp.Neg(this=exp.Literal.number("1e3"))) == "fraction"
    assert sf._number_shape(exp.Literal.string("1")) is None
