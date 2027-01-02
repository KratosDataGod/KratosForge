"""WR-1333: ISNULL of a text + chain cuts its second value to the whole chain's length.

ISNULL's answer has its first value's type (functions/isnull-transact-sql), and T-SQL types a concatenation of sized
text with the lengths added up (language-elements/string-operators-concatenation-transact-sql): varchar(3) + 'x' is
varchar(4). It's nvarchar when a side is, at most 8000 (varchar) or 4000 (nvarchar) long, and char only when every
side is. The local engine used to cut to the first side's length (varchar(3) here). A chain with a side whose length
can't be told (MAX, or '') is left uncut; it used to be cut to the first side's length.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata.tsql import _text_chain_type


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("isnullchain") / "app" / "local-data")
    e = local.engine(local.create("IsnullChain")["id"])
    e.execute("CREATE TABLE dbo.t (a VARCHAR(3), b CHAR(2), m VARCHAR(MAX), w VARCHAR(6000))", dialect="tsql")
    e.execute("INSERT INTO dbo.t VALUES (NULL, NULL, NULL, NULL)", dialect="tsql")
    yield e
    local.close_all()


@pytest.mark.parametrize("sql, want", [
    ("SELECT ISNULL(a + 'x', 'abcdefgh') FROM dbo.t", "abcd"),  # varchar(3) + varchar(1)
    ("SELECT ISNULL(a + a, 'abcdefgh') FROM dbo.t", "abcdef"),
    ("SELECT ISNULL(a + b, 'abcdefgh') FROM dbo.t", "abcde"),  # varchar + char is varchar
    ("SELECT '[' + ISNULL(b + b, 'ab') + ']' FROM dbo.t", "[ab  ]"),  # char(2) + char(2) is char(4), padded
    ("SELECT '[' + ISNULL(a + b, 'ab') + ']' FROM dbo.t", "[ab]"),  # varchar + char isn't char: not padded
    ("SELECT ISNULL(CAST(NULL AS VARCHAR(3)) + 'xy', 'abcdefgh')", "abcde"),
    ("SELECT ISNULL((a + 'x') + a, 'abcdefghij') FROM dbo.t", "abcdefg"),  # brackets don't change the length
    ("SELECT ISNULL(a + 'x', 'ab') FROM dbo.t", "ab"),
    ("SELECT ISNULL(a + N'xy', 'abcdefgh') FROM dbo.t", "abcde"),  # nvarchar(5)  # shorter than the chain: not padded
    ("SELECT ISNULL(a + m, 'abcdefgh') FROM dbo.t", "abcdefgh"),  # MAX: not cut, as for any length it can't tell
    ("SELECT ISNULL(a, 'abcdefgh') FROM dbo.t", "abc"),  # one value: its own length, as before
])
def test_isnull_cuts_to_the_chains_length(engine, sql, want):
    assert engine.execute(sql, dialect="tsql")["rows"] == [[want]]


def test_a_varchar_chain_is_at_most_8000_long(engine):
    rows = engine.execute("SELECT LEN(ISNULL(w + w, REPLICATE(CAST('a' AS VARCHAR(MAX)), 9000))) FROM dbo.t",
                          dialect="tsql")["rows"]
    assert rows == [[8000]]


@pytest.mark.parametrize("sql, want", [
    ("SELECT a + 'x' FROM dbo.t", "VARCHAR(4)"),
    ("SELECT b + b FROM dbo.t", "CHAR(4)"),
    ("SELECT a + N'xy' FROM dbo.t", "NVARCHAR(5)"),
    ("SELECT w + w FROM dbo.t", "VARCHAR(8000)"),
    ("SELECT w + N'x' FROM dbo.t", "NVARCHAR(4000)"),
    ("SELECT a + '' FROM dbo.t", "VARCHAR"),  # '' has no length T-SQL's pages give: not cut
    ("SELECT a + m FROM dbo.t", "VARCHAR"),  # MAX: not cut
    ("SELECT a FROM dbo.t", None),  # not a chain
])
def test_the_chains_type(sql, want):
    import sqlglot
    from sqlglot.optimizer.annotate_types import annotate_types
    from sqlglot.optimizer.qualify import qualify
    schema = {"dbo": {"t": {"a": "VARCHAR(3)", "b": "CHAR(2)", "m": "VARCHAR(MAX)", "w": "VARCHAR(6000)"}}}
    tree = annotate_types(qualify(sqlglot.parse_one(sql, read="tsql"), schema=schema, dialect="tsql"),
                          schema=schema, dialect="tsql")
    got = _text_chain_type(tree.expressions[0].unalias())
    assert (got.sql("tsql") if got is not None else None) == want

