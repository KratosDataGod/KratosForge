"""SFN-031 (WR-257): a Snowflake regular expression with a non-greedy quantifier or a backreference, which
Snowflake's documentation says it doesn't support, or a lookaround, which RE2 can't read, is refused by name
with the step to take; and the pattern scan stays linear on a long run of unclosed classes."""

from __future__ import annotations

import time

import pytest

from fabric_desktop import snowflake_sql as sf
from fabric_desktop.spark_strings import java_pattern
from tests.cpu_time import gc_paused


@pytest.mark.parametrize(("pattern", "said"), [
    ("a.*?b", ("uses a non-greedy quantifier ('*?', '+?', '??'), which Snowflake's regular expressions don't support, "
              "so nothing ran. Use a narrower class, such as [^,]* in place of .*?.")),
    ("a+?", "non-greedy quantifier"),
    ("a{2}?", "non-greedy quantifier"),
    ("(a)\\\\1", ("uses a backreference ('\\1'), which Snowflake's regular expressions don't support (a replacement "
                 "can use one), so nothing ran. Rewrite the pattern without it.")),
    ("a(?=b)", ("uses a lookahead or lookbehind ('(?=', '(?!', '(?<=', '(?<!'), which RE2, the engine that runs it "
               "here, can't read, so nothing ran. Rewrite the pattern without it.")),
    ("(?<!a)b", "lookahead or lookbehind"),
])
def test_an_unsupported_pattern_is_refused_by_name(pattern, said):
    report = sf.translate(f"SELECT REGEXP_LIKE(x, '{pattern}') FROM t").statements[0]
    assert report.verdict == "not_translatable"
    assert [n.id for n in report.notes] == ["SFN-031"]
    assert said in report.notes[0].reason


@pytest.mark.parametrize("pattern", ["a*b?", "[?*]+", "a\\\\?", "[[:alpha:]]+", "a{2,3}"])
def test_a_supported_pattern_is_not_refused(pattern):
    report = sf.translate(f"SELECT REGEXP_LIKE(x, '{pattern}') FROM t").statements[0]
    assert "SFN-031" not in [n.id for n in report.notes]


def test_a_long_pattern_of_unclosed_classes_reads_in_linear_time():
    """'[' then '[:' over and over, with no ':]' to close any: each one was searched for to the end of the pattern,
    so 200 KB took seconds to translate. It is read once now. Spark's path refuses it before its own scan."""
    pattern = "[" + "[:" * 100_000
    with gc_paused():
        started = time.thread_time()
        sf.translate(f"SELECT REGEXP_LIKE(x, '{pattern}') FROM t")
        assert sf._unsupported_regex(pattern) is None
        with pytest.raises(ValueError, match="class inside a class"):
            java_pattern(pattern, "regexp_replace")
        assert time.thread_time() - started < 2.0


# WR-324: POSIX reads [[.x.]] and [[=x=]] as the bracket [x]; RE2 has neither and read [.x then a literal ], so
# REGEXP_LIKE('x', '[[.x.]]') ran and gave FALSE. They are refused by name in every function that reads a pattern.
@pytest.mark.parametrize("call", [
    "REGEXP_LIKE(x, '{p}')", "x RLIKE '{p}'", "REGEXP_SUBSTR(x, '{p}')", "REGEXP_REPLACE(x, '{p}', 'y')",
    "REGEXP_COUNT(x, '{p}')", "REGEXP_INSTR(x, '{p}')",
])
@pytest.mark.parametrize(("pattern", "shown"), [
    ("[[.x.]]", "[.x.]"), ("[[=x=]]", "[=x=]"), ("a[^[.-.]b]", "[.-.]"), ("[[:alpha:][=e=]]", "[=e=]"),
    ("[[.x.](?=c)]", "[.x.]"),  # the lookahead is inside RE2's class; this was RE2's own error
])
def test_a_collating_element_or_equivalence_class_is_refused_by_name(call, pattern, shown):
    report = sf.translate(f"SELECT {call.format(p=pattern)} FROM t").statements[0]
    assert report.verdict == "not_translatable"
    assert [n.id for n in report.notes] == ["SFN-031"]
    assert (f"uses a collating element or equivalence class ('{shown}'), which RE2, the engine that runs it here, "
            "reads as other characters, so nothing ran. Write the character itself in the brackets, as [x] for "
            "[[.x.]] or [[=x=]].") in report.notes[0].reason


@pytest.mark.parametrize("pattern", ["[.=x]", "x[.]", "[[.]", "[a=]", "[[:digit:].]", "\\\\[[.x.]"])
def test_dots_and_equals_that_open_nothing_are_not_refused(pattern):
    # outside a class, or a [. with no .] after it, is RE2's and POSIX's literal characters alike
    report = sf.translate(f"SELECT REGEXP_LIKE(x, '{pattern}') FROM t").statements[0]
    assert "SFN-031" not in [n.id for n in report.notes], pattern


def test_a_long_pattern_of_unclosed_collating_openers_reads_in_linear_time():
    with gc_paused():
        started = time.thread_time()
        assert sf._unsupported_regex("[" + "[." * 100_000) is None
        assert sf._unsupported_regex("[" + "[=" * 100_000) is None
        assert time.thread_time() - started < 2.0
