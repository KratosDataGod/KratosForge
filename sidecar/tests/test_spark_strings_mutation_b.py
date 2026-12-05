"""Spark SQL strings and regular expressions: cases the batch 586 mutation run showed no test pinned
(docs/quality/mutation/batch-586.md). Not run on Spark for this change: an expected value is what this PC
gives today, where Java's reading is plain (a number cast to text, a pattern that matches empty text at
every position), and a refusal is pinned by its words."""

from __future__ import annotations

import pytest

from fabric_desktop import sql
from fabric_desktop.duckdb_rows import duckdb_major


def rows(query: str):
    return sql.run(query).to_pylist()


def one(expression: str):
    return next(iter(rows("SELECT " + expression)[0].values()))


def test_regexp_instr_of_a_number_column_reads_it_as_text():
    assert one("regexp_instr(n, '3') FROM (SELECT 12345 AS n)") == 3


@pytest.mark.parametrize(("expression", "value"), [
    ("rlike('a😀', 'a+\\\\uD83D\\\\uDE00')", True),          # a \u pair right after a quantifier
    ("rlike('\U0010FC00', '\\\\uDBFF\\\\uDC00')", True),     # the last high half, with a low one
    ("rlike('', '\\\\uE000')", True),                  # the first character after the halves
])
def test_utf16_escapes_read_as_java_reads_them(expression, value):
    assert one(expression) is value


@pytest.mark.parametrize("half", ["D800", "DBFF", "DC00", "DFFF"])
def test_half_of_a_utf16_pair_on_its_own_is_refused_by_name(half):
    with pytest.raises(ValueError, match=f"half of a UTF-16 pair \\('\\\\u{half}'\\) on its own"):
        one(f"rlike('a', '\\\\u{half}')")


@pytest.mark.parametrize("pattern", ["\\\\d*", "^(?m)x*", "^a*|b*", "\\\\bx*", "[^a]*b*"])
def test_regexp_replace_with_a_pattern_that_can_match_empty_text_after_a_match_is_refused(pattern):
    with pytest.raises(ValueError, match="^regexp_replace can't run on this PC with a pattern that can match empty"):
        one(f"regexp_replace('abc', '{pattern}', 'x')")


@pytest.mark.parametrize(("expression", "value"), [
    # RE2 can't read these without their anchors ('*' alone), so they are left to run as they are
    ("regexp_replace('abc', '^*', 'x')", "xaxbxcx"),
    ("regexp_replace('ab', '$*', 'x')", "xaxbx"),
    ("regexp_extract_all('abc', '^*', 0)", ["", "", "", ""]),
])
def test_a_repeated_anchor_matches_empty_text_everywhere(expression, value):
    assert one(expression) == value


def test_an_anchor_after_a_negated_class_counts_as_an_anchor():
    query = "regexp_extract_all('ab', '[^a]*$', 0)"
    if duckdb_major() < 2:
        with pytest.raises(ValueError, match="at an anchor or word boundary"):
            one(query)
    else:
        assert isinstance(one(query), list)


def test_every_concatenation_with_a_null_is_text():
    table = sql.run("SELECT 'a' || NULL AS x, 'b' || NULL AS y, concat('c', NULL) AS z")
    assert table.to_pylist() == [{"x": None, "y": None, "z": None}]
    assert [str(t) for t in table.schema.types] == ["string", "string", "string"]
