"""support_bundle.py: escaped values written plainly before redaction, as each kind of escape is undone (mutation
batch 693, docs/quality/mutation/batch-693.md). JSON's backslash-u escapes and their surrogate pairs, a bytes
repr's backslash-x bytes, and a URL's percent bytes, undone up to four levels deep; and about.json written as
text, not escaped. Backslashes are built with BS so no escape in this file is read by Python itself."""

from __future__ import annotations

import json

import pytest

from fabric_desktop import app_settings, support_bundle
from tests.test_support_bundle import pc  # noqa: F401  (a fixture)

BS = "\\"
E_ACUTE = chr(0xE9)


@pytest.mark.parametrize("text, plain", [
    (BS + "u00e9", E_ACUTE),  # a JSON escape of a printable letter past ASCII
    (BS * 3 + "u00e9", BS * 2 + E_ACUTE),  # the escaped backslashes before it are kept
    (BS * 2 + "u00e9", BS * 2 + "u00e9"),  # an escaped backslash, then plain text
    (BS + "u0041", BS + "u0041"),  # ASCII stays as it was written
    (BS + "u200b", BS + "u200b"),  # a character that isn't printable stays escaped
    (BS + "ud83d", BS + "ud83d"),  # half a surrogate pair stays as it was
    (BS + "ud83d" + BS + "ude00", chr(0x1F600)),  # a whole pair is one character
])
def test_a_json_escape_is_written_plainly_only_for_a_printable_character_past_ascii(text, plain):
    assert support_bundle._plain(text) == plain


@pytest.mark.parametrize("text, plain", [
    ("b" + BS + "xc3" + BS + "xa9", "b" + E_ACUTE),  # UTF-8 bytes of one letter
    ("b" + BS + "x41", "b" + BS + "x41"),  # an ASCII byte a bytes repr escaped stays escaped
    ("b" + BS + "xf0" + BS + "x9f" + BS + "x98" + BS + "x80", "b" + chr(0x1F600)),
    ("b" + BS + "x80", "b" + BS + "x80"),  # a byte that isn't UTF-8 stays escaped
    ("b" + BS + "xff", "b" + BS + "xff"),
    ("b" + BS + "x22", "b" + BS + "x22"),  # a quote
    ("b" + BS + "xc3" + BS + "xa9" + BS + "x22", "b" + E_ACUTE + BS + "x22"),  # each byte as it was
])
def test_bytes_escapes_are_written_plainly_byte_by_byte(text, plain):
    assert support_bundle._plain(text) == plain


@pytest.mark.parametrize("text, plain", [
    ("%40", "@"),
    ("%41", "A"),  # a URL's ASCII is written plainly
    ("%C3%A9", E_ACUTE),
    ("%EF%BC%81", chr(0xFF01)),  # a printable character past the surrogates' range
    ("%F0%9F%98%80", chr(0x1F600)),  # and one past the first plane
    ("%5C", "/"),  # a backslash would start an escape in JSON
    ("%22", "%22"),  # a quote stays escaped
    ("%0A", "%0A"),  # so does a line break
    ("%80", "%80"),  # and a byte that isn't UTF-8
    ("%FF", "%FF"),
    ("a%2540b", "a@b"),  # escaped twice: two rounds
    ("%25252540", "@"),  # four levels: four rounds
    ("%2525252540", "%40"),  # five levels: only four are undone
])
def test_url_escapes_are_undone_up_to_four_levels(text, plain):
    assert support_bundle._plain(text) == plain


def test_byte_char_writes_one_character_as_a_bundle_shows_it():
    assert support_bundle._byte_char(BS, "%") == "/"
    assert support_bundle._byte_char(BS, BS + "x") == BS + "x5C"
    assert support_bundle._byte_char("A", "%") == "A"
    assert support_bundle._byte_char("A", BS + "x") == BS + "x41"
    assert support_bundle._byte_char(E_ACUTE, BS + "x") == E_ACUTE
    assert support_bundle._byte_char('"', "%") == "%22"
    assert support_bundle._byte_char(chr(0xDC80), "%") == "%80"
    assert support_bundle._byte_char(chr(0xDCFF), BS + "x") == BS + "xFF"


def test_about_json_is_text_so_a_character_that_isnt_printable_is_kept_as_it_is(pc):  # noqa: F811
    """With every non-ASCII character escaped, one that isn't printable would stay escaped in the bundle."""
    zero_width = chr(0x200B)
    app_settings.user_path().write_text(json.dumps({"sql_temp_dir": f"D:{BS}Temp{zero_width}x"}), encoding="utf-8")
    about = support_bundle._files(pc, None)["about.json"]
    assert zero_width in about
    assert BS + "u200b" not in about
