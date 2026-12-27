"""secret_redaction.py (cov41): what happens with nothing remembered, values that aren't text, a hash that matches
by chance, tails shorter than a value can be, and closing the log stream twice. Made-up values only."""

from __future__ import annotations

import io

import pytest

from fabric_desktop import secret_redaction as sr

VALUE = "made-up-token-9f3e"


@pytest.fixture(autouse=True)
def _clean():
    sr.forget_all()
    yield
    sr.forget_all()


def test_a_value_that_isnt_text_or_bytes_is_not_remembered():
    sr.remember(12345678)
    sr.remember(None)
    assert not sr.active() and sr.longest() == 0
    assert sr.redact("12345678") == "12345678"


def test_with_nothing_remembered_nothing_is_held_back_or_moved():
    assert sr.partial_tail("abcdef") == 0
    assert sr.safe_cut("line one\nline two", 9) == 9


def test_a_tail_whose_hash_matches_by_chance_is_not_held_back(monkeypatch):
    # With every hash 0, each end of any text matches a remembered start's hash; the text check must refuse it.
    monkeypatch.setattr(sr, "_MOD", 1)
    sr.remember(VALUE)
    assert sr.partial_tail("nothing secret here zz") == 0
    assert sr.partial_tail("prefix made-up") == len("made-up")


def test_mask_tail_leaves_short_lines_and_values_with_no_printable_form_alone():
    assert sr.mask_tail("ab\ncd", [VALUE]) == "ab\ncd"
    assert sr.mask_tail("value: made", ["ab", 42]) == "value: made"


def test_mask_tail_masks_the_longest_start_and_stops_at_shorter_matches_of_other_values():
    # The second value also ends in "cdef" but would match a shorter start than the first one already did.
    out = sr.mask_tail("cut at abcdef", ["abcdefghij", "zzcdef12"])
    assert out == "cut at [REDACTED]"


def test_closing_the_log_stream_twice_writes_its_held_text_once():
    under = io.StringIO()
    stream = sr.RedactedStream(under)
    stream.write("held part")
    stream.close()
    stream.close()
    assert under.getvalue() == "held part" and stream.closed and not under.closed
