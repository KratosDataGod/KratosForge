"""Mutation batch 623: where DDL-012 finds DEFAULT in INSERT, UPDATE and MERGE (sqlcompat/rules.py).

A re-score of batch 171 found survivors in the DEFAULT reader added since (WR-700): a later row of
VALUES, DEFAULT after a WHERE or inside a call, and statements that end at DEFAULT. Some statements are
not valid SQL on purpose: the rules must read them without failing."""

import pytest

from fabric_desktop.sqlcompat import analyze


def _found(sql, target="warehouse"):
    """(rule, the SQL text the finding points at) for each finding, in report order."""
    return [(d["rule"], sql[d["from"]:d["to"]]) for d in analyze(sql, target)["diagnostics"]]


CASES = [
    # DEFAULT in the first row of VALUES, and in a later one
    ("INSERT INTO t VALUES (1, DEFAULT)", [("DDL-012", "DEFAULT")]),
    ("INSERT INTO t VALUES (1, 2), (3, DEFAULT)", [("DDL-012", "DEFAULT")]),
    ("INSERT INTO t VALUES (1, 2), (3, 4), (DEFAULT, 5)", [("DDL-012", "DEFAULT")]),
    # a call in the row is read as a call; DEFAULT beside it is still the row's
    ("INSERT INTO t VALUES (f(1), DEFAULT)", [("FN-001", "f"), ("DDL-012", "DEFAULT")]),
    # DEFAULT in a call or a select list of INSERT ... SELECT isn't a VALUES row
    ("INSERT INTO t SELECT f(DEFAULT)", [("FN-001", "f")]),
    ("INSERT INTO t SELECT a, DEFAULT FROM s", []),
    # = DEFAULT after the SET list's WHERE isn't a SET item
    ("UPDATE t SET a = 1 FROM s WHERE s.b = DEFAULT", []),
    ("UPDATE t SET a = 1 WHERE b = DEFAULT", []),
    ("UPDATE t SET a = DEFAULT WHERE b = 1", [("DDL-012", "DEFAULT")]),
    # a statement that ends at DEFAULT, or inside its row
    ("INSERT INTO t DEFAULT", [("SYN-007", "DEFAULT")]),
    ("INSERT INTO t VALUES (1, DEFAULT", [("DDL-012", "DEFAULT")]),
]


@pytest.mark.parametrize("sql, expected", CASES)
def test_default_is_found_only_where_insert_or_update_asks_for_it(sql, expected):
    assert _found(sql) == expected
