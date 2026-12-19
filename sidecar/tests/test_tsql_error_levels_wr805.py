"""WR-805: the levels of 1011, 1033, 8155 and 8156 as Microsoft Learn's Database Engine events and errors lists
give them (1000 to 1999: 1011 is 15 and 1033 is 16; 8000 to 8999: 8155 and 8156 are 15)."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import tsql_errors


@pytest.mark.parametrize("message, shown", [
    ("The correlation name 'a' is specified multiple times in a FROM clause.", "Msg 1011, Level 15: "),
    ("The ORDER BY clause is invalid in views, inline functions, derived tables, subqueries, and common table "
     "expressions, unless TOP, OFFSET or FOR XML is also specified.", "Msg 1033, Level 16: "),
    ("No column name was specified for column 1 of 's'.", "Msg 8155, Level 15: "),
    ("The column 'a' was specified multiple times for 's'.", "Msg 8156, Level 15: "),
])
def test_each_error_prints_learns_level(message, shown):
    assert tsql_errors.numbered(message) == shown + message
