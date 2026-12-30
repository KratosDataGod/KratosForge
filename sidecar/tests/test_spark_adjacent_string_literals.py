"""Adjacent string literals in Spark SQL, as Spark 3.5.3 reads them (WR-1305).

Spark's parser makes one literal of strings written next to each other: 'yyyy' '-MM' is 'yyyy-MM', and
'it''s' is 'its' (a doubled quote isn't an escape in Spark). This PC read them as a concat of the parts, so
date_format took the parts for an expression rather than a pattern and answered with the pattern's own text,
date_format(ts, 'yyyy-MM-dd''T''HH:mm:ss') among them, which Spark stops on (T isn't a pattern letter)."""

from __future__ import annotations

import pytest

from fabric_desktop.notebook import Kernel

TS = "TIMESTAMP'2024-01-02 03:04:05'"


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


def test_adjacent_strings_are_one_literal_with_spark_names(spark):
    df = spark.sql(f"SELECT 'a' 'b', 'it''s', date_format({TS}, 'yyyy' '-MM')")
    assert df.columns == [
        "ab",
        "its",
        "date_format(TIMESTAMP '2024-01-02 03:04:05', yyyy-MM)",
    ]
    assert tuple(df.collect()[0]) == ("ab", "its", "2024-01")


def test_quotes_backslashes_and_double_quoted_parts_join_as_spark_joins_them(spark):
    row = spark.sql(
        "SELECT 'x' \"y\" 'z' AS q, 'p\\'q' 'r' AS e, 'n\\n' 'm' AS nl, 'b\\\\' 's' AS bs, '''at'' HH' AS h, "
        "'a' /* c */ 'b' AS c"
    ).collect()[0]
    assert tuple(row) == ("xyz", "p'qr", "n\nm", "b\\s", "at HH", "ab")


def test_a_concat_call_and_pipes_keep_their_names(spark):
    assert spark.sql("SELECT concat('a', 'b'), 'a' || 'b'").columns == [
        "concat(a, b)",
        "concat(a, b)",
    ]


@pytest.mark.parametrize(
    "pattern", ["'yyyy-MM-dd''T''HH:mm:ss'", "'yyyy-MM-dd' 'T' 'HH'"]
)
def test_date_format_pattern_with_an_unquoted_letter_stops_as_in_spark(spark, pattern):
    with pytest.raises(ValueError, match="'T' isn't a pattern letter"):
        spark.sql(f"SELECT date_format({TS}, {pattern})").collect()
