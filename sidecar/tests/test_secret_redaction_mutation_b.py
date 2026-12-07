"""secret_redaction's rules for the pipe to the engine and its edges (docs/quality/mutation/batch-746.md).

A kernel's own process passes each value it remembers to the engine (``forward_to``, ``wire``), and the
engine takes it back with ``remember_wire``, within ``WIRE_CHARS`` and ``WIRE_VALUES``. Nothing here starts
a kernel: the pieces are called directly. conftest forgets every value around each test."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
from pathlib import Path

import pytest

from fabric_desktop import secret_redaction as sr
from fabric_desktop.secret_redaction import REDACTED

SIDECAR = Path(__file__).resolve().parents[1]


@pytest.fixture
def forwarded():
    seen = []
    sr.forward_to(seen.append)
    try:
        yield seen
    finally:
        sr.forward_to(None)


def test_a_new_value_is_forwarded_once_and_a_known_one_not_again(forwarded):
    sr.remember("tok-1234")
    sr.remember("tok-1234")
    sr.remember("ab")  # too short to be redacted, so nothing to pass on
    assert forwarded == ["tok-1234"]


def test_a_forward_that_fails_still_leaves_the_value_masked_here():
    def gone(value):
        raise BrokenPipeError("engine gone")

    sr.forward_to(gone)
    try:
        sr.remember("tok-5678")
    finally:
        sr.forward_to(None)
    assert sr.redact("x tok-5678") == f"x {REDACTED}"


def test_wire_writes_text_as_text_and_bytes_as_base64_and_nothing_else():
    assert sr.wire("tok-1234") == {"text": "tok-1234"}
    assert sr.wire(b"\x00\xffkey") == {"bytes": base64.b64encode(b"\x00\xffkey").decode("ascii")}
    assert sr.wire(bytearray(b"keyz")) == {"bytes": "a2V5eg=="}
    assert sr.wire(1234) is None and sr.wire(None) is None


def test_remember_wire_takes_text_and_bytes_back():
    sr.remember_wire(sr.wire("tok-1234"))
    sr.remember_wire(sr.wire(b"raw-secret"))
    assert sr.redact("tok-1234 raw-secret") == f"{REDACTED} {REDACTED}"


@pytest.mark.parametrize("message", [None, "tok-1234", {"bytes": None}, {"bytes": 1234}, {"bytes": "not base64!"},
                                     {"text": 1234}, {}])
def test_remember_wire_drops_a_malformed_message_without_a_word(message):
    sr.remember_wire(message)
    assert not sr.active()


def test_remember_wire_takes_a_value_of_exactly_wire_chars_and_not_one_more():
    assert sr.WIRE_CHARS == 64 * 1024
    sr.remember_wire({"text": "b" * (sr.WIRE_CHARS + 1)})
    sr.remember_wire(sr.wire(b"c" * (sr.WIRE_CHARS + 1)))
    assert not sr.active()
    sr.remember_wire({"text": "a" * sr.WIRE_CHARS})
    assert sr.redact("a" * sr.WIRE_CHARS) == REDACTED
    sr.remember_wire(sr.wire(b"\xfe" * sr.WIRE_CHARS))
    assert sr.redact(repr(b"\xfe" * sr.WIRE_CHARS)[2:-1]) == REDACTED


def test_remember_wire_takes_at_most_wire_values(monkeypatch):
    monkeypatch.setattr(sr, "WIRE_VALUES", 2)
    for v in ("tok-0001", "tok-0002", "tok-0003"):
        sr.remember_wire({"text": v})
    assert sr.redact("tok-0001 tok-0002 tok-0003") == f"{REDACTED} {REDACTED} tok-0003"


def test_forget_all_counts_wire_values_from_0_again(monkeypatch):
    monkeypatch.setattr(sr, "WIRE_VALUES", 1)
    sr.remember_wire({"text": "tok-0001"})
    sr.remember_wire({"text": "tok-0002"})
    assert sr.redact("tok-0002") == "tok-0002"
    sr.forget_all()
    sr.remember_wire({"text": "tok-0003"})
    assert sr.redact("tok-0003") == REDACTED


def test_a_value_too_short_to_redact_isnt_counted_against_wire_values(monkeypatch):
    monkeypatch.setattr(sr, "WIRE_VALUES", 1)
    sr.remember_wire({"text": "ab"})
    sr.remember_wire({"text": "tok-0001"})
    assert sr.redact("tok-0001") == REDACTED


def test_the_longest_bytes_value_and_ascii_text_fit_one_line_the_engine_reads():
    for value in (b"\xff" * sr.WIRE_CHARS, "a" * sr.WIRE_CHARS, "é" * sr.WIRE_CHARS):
        line = json.dumps({"secret": sr.wire(value)}, default=str)
        assert len(line) <= sr.WIRE_LINE


def test_a_json_form_that_keeps_non_ascii_is_redacted():
    value = 'pa"sséw'  # pragma: allowlist secret (test value)
    sr.remember(value)
    text = json.dumps({"k": value}, ensure_ascii=False)
    assert value not in text and sr.redact(text) == '{"k": "' + REDACTED + '"}'


def test_values_that_arent_text_or_bytes_are_passed_over_by_the_helpers():
    assert sr.redact_values("x tok-1234", [None, 5, "tok-1234"]) == f"x {REDACTED}"
    assert sr.mask_cut("x tok-12...", [None, 5, "tok-1234"]) == f"x {REDACTED}..."
    assert sr.mask_tail("x tok-12", [7, "tok-1234"]) == f"x {REDACTED}"


def test_partial_tail_and_safe_cut_with_nothing_remembered():
    assert sr.partial_tail("abcd") == 0
    assert sr.safe_cut("abcdef", 3) == 3


def test_a_tail_whose_hash_matches_by_chance_isnt_held(monkeypatch):
    sr.remember("tok-1234")
    h = (ord("z") * sr._BASE + ord("q")) % sr._MOD  # the hash of a start "zq", as remember keeps it
    monkeypatch.setattr(sr, "_starts", sr._starts | {sr._key(2, h)})
    assert sr.partial_tail("abc zq") == 0


def test_safe_cut_stops_at_a_value_that_starts_after_the_cut():
    sr.remember("tok-1234")
    assert sr.safe_cut("abcdef tok-1234 end", 3) == 3
    assert sr.safe_cut("abcdef tok-1234 end", 10) == 7


def test_longest_is_0_before_any_value_is_remembered():
    code = "from fabric_desktop import secret_redaction as s; print(s.longest(), s.partial_tail('abcd'))"
    out = subprocess.run([sys.executable, "-c", code], cwd=SIDECAR, capture_output=True, text=True, timeout=120)
    assert out.stdout.split() == ["0", "0"], out.stderr


def test_a_value_in_quotes_is_replaced_and_its_quotes_kept():
    sr.remember("tok-1234")
    assert sr.redact("print('tok-1234')") == f"print('{REDACTED}')"


def test_a_value_is_replaced_as_ascii_prints_it_with_both_quotes():
    value = "pa'ss\"wé"  # pragma: allowlist secret (test value)
    sr.remember(value)
    assert sr.redact(ascii(value)) == f"'{REDACTED}'"


def test_a_json_u_escape_in_upper_case_hex_is_replaced():
    sr.remember("péss-word")
    assert sr.redact('{"k": "p\\u00E9ss-word"}') == '{"k": "' + REDACTED + '"}'
    assert sr.redact('{"k": "p\\u00e9ss-word"}') == '{"k": "' + REDACTED + '"}'


def test_a_part_write_holds_back_every_start_up_to_the_longest_but_one():
    sr.remember("tok-1234")
    assert sr.longest() == 8
    assert sr.partial_tail("x tok-123") == 7 and sr.partial_tail("x t") == 1


def test_mask_tail_masks_a_start_of_four_and_not_a_whole_value():
    values = ["tok-1234"]
    assert sr.mask_tail("x tok-", values) == f"x {REDACTED}"
    assert sr.mask_tail("tok-", values) == REDACTED
    assert sr.mask_tail("x tok", values) == "x tok"
    assert sr.mask_tail("x tok-1234", values) == "x tok-1234"
    assert sr.mask_tail("x tok-123...\nnext", values) == f"x {REDACTED}...\nnext"
