"""Mutation batch 709 (docs/quality/mutation/batch-709.md): a hover card shows a value unless it is
asked to hide it."""

from __future__ import annotations

from fabric_desktop import intellisense


def test_a_value_is_not_hidden_unless_asked():
    assert intellisense.describe("n", 5)["value"] == ""
    assert intellisense.describe("n", 5, preview=repr)["value"] == "5"
    assert intellisense.describe("n", 5, hidden=True, preview=repr)["value"] == "hidden"


def test_python_text_keeps_a_magic_line_as_long_as_it_was():
    # python_text (read by nblint since #3463) swaps a magic for `pass` padded to the line's length.
    text, offset = intellisense.python_text("%matplotlib inline\n  !pip list\nx = 1")
    assert offset == 0
    assert text.split("\n") == ["pass" + " " * 14, "  pass" + " " * 5, "x = 1"]
    # a magic shorter than `pass` gets no padding at all
    assert intellisense.python_text("%ls") == ("pass", 0)
