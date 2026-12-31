"""WR-326: the regular expression constructs RE2 (DuckDB's engine, on this PC) reads differently from Snowflake's
POSIX ERE, each one either run with the same answer, rewritten, or refused by name (SFN-031). The table is in
docs/engines.md, "Regular expressions in Snowflake SQL"; each of its rows is a case here. The expected answers
come from POSIX ERE and Snowflake's regular expression functions page (read 2026-11-30); no Snowflake account
was used."""

from __future__ import annotations

import time

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf
from tests.cpu_time import gc_paused


def value(sql: str):
    t = sf.translate(sql)
    assert t.runnable, [n.reason for s in t.statements for n in s.notes]
    return duckdb.connect().execute(t.duckdb_sql).fetchall()[0][0]


def refusal(pattern: str) -> str:
    report = sf.translate(f"SELECT REGEXP_LIKE(x, '{pattern}') FROM t").statements[0]
    assert report.verdict == "not_translatable", pattern
    assert [n.id for n in report.notes] == ["SFN-031"]
    return report.notes[0].reason


# Rows that run with the same answer
@pytest.mark.parametrize(("sql", "want"), [
    ("SELECT REGEXP_SUBSTR('xaby-12', 'a.y-[0-9]{2}')", "aby-12"),
    ("SELECT REGEXP_SUBSTR('aaab', 'a{2,}b')", "aaab"),
    ("SELECT REGEXP_SUBSTR('abab', '(ab)+')", "abab"),
    ("SELECT REGEXP_LIKE('b', '[^a-c]')", False),
    ("SELECT REGEXP_LIKE('a]', '[]a]+')", True),
    ("SELECT REGEXP_LIKE('a-', '[a-]+')", True),
    ("SELECT REGEXP_SUBSTR('id: 42 x', '\\\\d+')", "42"),
    ("SELECT REGEXP_SUBSTR('a_1 b', '\\\\w+')", "a_1"),
    ("SELECT REGEXP_LIKE('a b', 'a\\\\sb')", True),
    ("SELECT REGEXP_LIKE('a1', '[[:alpha:]][[:digit:]]')", True),
    ("SELECT REGEXP_SUBSTR('(NY)', '\\\\([[:alnum:]]+\\\\)')", "(NY)"),  # the page's own example
    ("SELECT REGEXP_LIKE('a\nb', 'a.b')", False), ("SELECT REGEXP_LIKE('a\nb', 'a.b', 's')", True),
    ("SELECT REGEXP_COUNT('a\nb', '^.', 1, 'm')", 2), ("SELECT REGEXP_LIKE('A', 'a', 'ci')", True),
    ("SELECT REGEXP_SUBSTR('abc', '')", None), ("SELECT REGEXP_LIKE('', '')", True),
])
def test_a_construct_both_read_alike_gives_the_same_answer(sql, want):
    assert value(sql) == want


# Rows refused by name
@pytest.mark.parametrize(("pattern", "said"), [
    ("a.*?b", "a non-greedy quantifier"),
    ("(a)\\\\1", "a backreference ('\\1')"),
    ("a(?=b)", "a lookahead or lookbehind"), ("(?<!a)b", "a lookahead or lookbehind"),
    ("(?>a)b", "an atomic group ('(?>')"),
    ("a**", "a quantifier right after another"), ("a*+", "a quantifier right after another"),
    ("a?*", "a quantifier right after another"), ("a{2}{3}", "a quantifier right after another"),
    ("a+{2}", "a quantifier right after another"),
    ("a{,3}", "a repeat with no lower bound ('{,3}')"),
    ("a{,}", "a repeat with no lower bound ('{,}')"),
    ("[[.x.]]", "a collating element or equivalence class ('[.x.]')"),
    ("[[=x=]]", "a collating element or equivalence class ('[=x=]')"),
    ("\\\\<word", "a word start or end ('\\<')"), ("word\\\\>", "a word start or end ('\\>')"),
    ("a\\\\Z", "'\\Z' (the end, or just before a final line break)"),
    ("\\\\C", "'\\C', which RE2, the engine that runs it here, reads as any one byte"),
])
def test_a_construct_re2_cant_read_or_reads_another_way_is_refused_by_name(pattern, said):
    assert said in refusal(pattern)


@pytest.mark.parametrize("pattern", [
    "(a*)*", "a{0,3}", "a\\\\*+", "\\\\{,3}", "[\\\\<>]", "[*+?]{2}", "a{2}b{3}", "(a+){2}", "[a{,3}]",
    "a|b*", "\\\\d+\\\\.\\\\d*",
])
def test_lookalikes_are_not_refused(pattern):
    # a group, an escaped quantifier or brace, and a quantifier or brace inside brackets are what they look like
    report = sf.translate(f"SELECT REGEXP_LIKE(x, '{pattern}') FROM t").statements[0]
    assert "SFN-031" not in [n.id for n in report.notes], pattern


def test_a_long_pattern_is_cut_in_the_refusal():
    pattern = "a" * 5000 + "(?=b)"
    reason = refusal(pattern)
    assert len(reason) < 600 and "... (5,005 characters)" in reason
    collating = "[[." + "x" * 5000 + ".]]"
    assert "('[. ... .]')" in refusal(collating) and len(refusal(collating)) < 600
    no_low = "a{," + "9" * 50_000 + "}"
    assert "characters)" in refusal(no_low) and len(refusal(no_low)) < 600


def test_the_scan_stays_linear():
    with gc_paused():
        started = time.thread_time()
        for pattern in ("a" * 200_000, "[" + "[." * 100_000, "\\\\" * 100_000, "{" * 100_000, "a{,}" * 50_000):
            sf._unsupported_regex(pattern)
        assert time.thread_time() - started < 2.0


# Rows that can still differ: RE2's answer is what runs here (docs/engines.md lists them)
@pytest.mark.parametrize(("sql", "re2"), [
    ("SELECT REGEXP_SUBSTR('ab', 'a|ab')", "a"),   # POSIX: the longest, 'ab'
    ("SELECT REGEXP_LIKE('5', '[\\\\d]')", True),  # POSIX: a backslash or d
    ("SELECT REGEXP_LIKE('A', '(?i)a')", True),
])
def test_what_snowflakes_page_doesnt_settle_runs_as_re2_reads_it(sql, re2):
    assert value(sql) == re2


# DuckDB 1.x counts some empty matches at an anchor or boundary twice: refused by name there, run on 2.0
EMPTY_AT_BOUNDARY = [
    ("SELECT REGEXP_COUNT('one two', '\\\\b')", 4), ("SELECT REGEXP_COUNT('one two', '\\\\B')", 4),
    ("SELECT REGEXP_INSTR('one two', '\\\\b', 1, 3)", 5),
    ("SELECT ARRAY_SIZE(REGEXP_SUBSTR_ALL('one two', '\\\\b'))", 4),
    ("SELECT REGEXP_SUBSTR('one two', '\\\\b', 1, 3)", ""),
    ("SELECT REGEXP_COUNT('a\nb', '^', 1, 'm')", 2),
]


@pytest.mark.parametrize(("sql", "want"), EMPTY_AT_BOUNDARY)
def test_an_empty_match_at_a_boundary_is_counted_once_or_refused(sql, want):
    from fabric_desktop.duckdb_rows import duckdb_major
    t = sf.translate(sql)
    if duckdb_major() < 2:
        assert not t.runnable and "counts some of those empty matches twice" in t.statements[0].notes[0].reason
    else:
        assert duckdb.connect().execute(t.duckdb_sql).fetchall()[0][0] == want


@pytest.mark.parametrize(("sql", "want"), [
    ("SELECT REGEXP_COUNT('one two', '\\\\w+')", 2), ("SELECT REGEXP_COUNT('ab ab', '^ab')", 1),
    ("SELECT REGEXP_SUBSTR('one two', '\\\\b')", ""), ("SELECT REGEXP_COUNT('one two', '\\\\bt')", 1),
])
def test_a_pattern_that_cant_match_empty_or_matches_once_runs(sql, want):
    assert value(sql) == want
