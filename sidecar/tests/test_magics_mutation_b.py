"""magics.py's ``words`` at its edges, from the batch 663 re-score (docs/quality/mutation/batch-663.md).

``_closes`` decides whether a ``\\"`` inside double quotes ends the word: only a backslash followed by
a quote is that pair, and it ends the word only where the rest of the line then reads with every quote
closed. Three lines no earlier test told apart from a slip in either rule.
"""

from __future__ import annotations

from fabric_desktop.magics import words


def test_only_a_backslash_before_a_quote_is_read_as_the_pair():
    # The rest after the \" (' """') leaves a quote open, so the \" is a quote in the word; the next
    # quote closes it, and the empty "" after that adds nothing. A slip that read other pairs refuses it.
    assert words('"\\" """') == ['" ']


def test_a_pair_ends_the_word_only_when_the_rest_then_reads_closed():
    line = '\\"\\" "\'\\" \''
    assert line == "\\\"\\\" \"'\\\" '"
    assert words(line) == ['\\" \\" ']


def test_a_pair_before_a_space_ends_the_word_when_the_next_word_closes_too():
    # \"\" twice: each is a backslash, a quoted backslash that ends there (as in "C:\My Folder\"),
    # because the rest of the line, read from just after the pair, closes every quote.
    assert words('\\"\\" \\"\\"') == ["\\\\", "\\\\"]
