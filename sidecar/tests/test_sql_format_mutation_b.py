"""sql_format.py: a string left open in a query that starts with a quote (mutation batch 714,
docs/quality/mutation/batch-714.md). The scan for -- comments stops at a string with no closing quote; it
doesn't read the "not found" -1 as a doubled quote and start again from the query's first character."""

from __future__ import annotations

import threading

from fabric_desktop.sql_format import _line_comments


def test_a_string_left_open_ends_the_scan_even_when_the_query_starts_with_a_quote():
    """Run in a thread, so a scan that never ends fails the test rather than hanging it."""
    found: list[set[str]] = []
    scan = threading.Thread(target=lambda: found.append(_line_comments("'a' -- one\n|| 'b")), daemon=True)
    scan.start()
    scan.join(timeout=10)
    assert found == [{"one"}]
