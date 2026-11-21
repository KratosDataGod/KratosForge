"""Rules that read text from outside (notebook cells, SQL, git's and ruff's output, column types) and used
to read parts of it again from every character of a long run, so a crafted cell or line took seconds.

Each fix keeps what the rule finds and only stops the rereading, usually by starting where a run starts
(a lookbehind) or by skipping what can't close. The checks here are deterministic: what each rule finds,
and that the guard that keeps it linear is in place. Timing is checked only where no guard can be named.
"""

from __future__ import annotations


from fabric_desktop import code_format


# ---- ruff's "line:column: message" (code_format._PARSE)

def test_ruff_s_position_is_read_from_a_numbers_first_digit():
    m = code_format._PARSE.search("error: Failed to parse cell.ipynb:cell 1:12:8: Expected an expression")
    assert m.groups() == ("12", "8", "Expected an expression")
    assert code_format._PARSE.search("1" * 5000) is None
    # From each digit of a long number every try read the rest again: 25,000 digits took 2.8 s.
    assert code_format._PARSE.pattern.startswith(r"(?<!\d)(\d+)")
