"""delta_cdf.py: a version's digits and how a long value is shown (mutation batch 705,
docs/quality/mutation/batch-705.md). A version of 19 digits is read, a negative one written with Python's
underscores is still refused as negative, and a value is shown whole up to 40 characters of its repr."""

from __future__ import annotations

import re

import pytest

from fabric_desktop import delta_cdf


def test_a_version_of_nineteen_digits_is_read():
    assert delta_cdf.bounds({"startingversion": "9223372036854775807"}) == {"starting_version": 9223372036854775807}
    assert delta_cdf.bounds({"startingversion": "0" * 30 + "5"}) == {"starting_version": 5}


def test_twenty_digits_are_past_any_version():
    with pytest.raises(ValueError, match="startingVersion '12345678901234567890' is past any table's versions"):
        delta_cdf.bounds({"startingversion": "12345678901234567890"})


def test_a_negative_version_int_reads_is_refused_as_negative():
    """int() reads "-1_0" as -10, though it isn't all digits after the minus sign."""
    with pytest.raises(ValueError, match="^endingVersion can't be negative"):
        delta_cdf.bounds({"startingversion": 0, "endingversion": "-1_0"})


def test_a_value_is_shown_whole_up_to_forty_characters_of_its_repr():
    whole = "x" * 38  # its repr is 40 characters
    with pytest.raises(ValueError, match=re.escape(f"startingVersion '{whole}' is past")):
        delta_cdf.bounds({"startingversion": whole})
    longer = "x" * 39  # 41: cut to 37 and three dots
    with pytest.raises(ValueError, match=re.escape("startingVersion '" + "x" * 36 + "... is past")):
        delta_cdf.bounds({"startingversion": longer})
