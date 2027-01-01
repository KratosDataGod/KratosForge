"""WR-1163: a chain of + joins text, or adds numbers, past a function whose result the local engine rewrites.

T-SQL's + joins two text values and adds a number to text made a number (string-concatenation-transact-sql,
data-type-precedence-transact-sql). The local engine turns a + of text into DuckDB's ||, inner first. Where one side
was LEFT, RIGHT, REPLACE, STUFF or ISNULL, sqlglot couldn't type the inner +, so the + around it stayed a +, and
DuckDB stopped with a binder error ("No function matches ... '+(VARCHAR, STRING_LITERAL)'"). Fuzz round 7 found
them; a warehouse answers each.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("plus") / "app" / "local-data")
    engine = local.engine(local.create("Plus")["id"])
    engine.execute("CREATE TABLE dbo.s (a VARCHAR(10))", dialect="tsql")
    engine.execute("INSERT INTO dbo.s VALUES ('abc')", dialect="tsql")
    yield engine
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("sql, want", [
    ("SELECT '[' + LEFT(a, 1) + ']' FROM dbo.s", "[a]"),
    ("SELECT '[' + RIGHT(a, 1) + ']' FROM dbo.s", "[c]"),
    ("SELECT '[' + REPLACE(a, 'a', '') + ']' FROM dbo.s", "[bc]"),
    ("SELECT '[' + STUFF(a, 1, 1, '') + ']' + '|' FROM dbo.s", "[bc]|"),
    ("SELECT '[' + ISNULL(RIGHT(a, 1), 'n') FROM dbo.s", "[c"),
    ("SELECT ISNULL(LEFT(a, 1), 'q') + 'x' + 'y' FROM dbo.s", "axy"),
    ("SELECT LEFT(a, 1) + 'x' + 'y' FROM dbo.s", "axy"),
    ("SELECT LEFT(a, 1) + RIGHT(a, 1) + 'z' FROM dbo.s", "acz"),
    ("SELECT '[' + LEFT(a, 1) + ']' + LTRIM(a) FROM dbo.s", "[a]abc"),
    ("SELECT '<' + LEFT(a, 2) + '-' + RIGHT(a, 2) + '>' FROM dbo.s", "<ab-bc>"),
])
def test_text_joins_past_a_rewritten_function(engine, sql, want):
    assert first(engine, sql) == want


def test_null_text_in_the_chain_gives_null(engine):
    assert first(engine, "SELECT '[' + LEFT(CAST(NULL AS VARCHAR(5)), 1) + ']' FROM dbo.s") is None


@pytest.mark.parametrize("sql, want", [
    ("SELECT 1 + LEFT('2', 1) + '4' FROM dbo.s", 7),
    ("SELECT LEFT('2', 1) + 1 + '4' FROM dbo.s", 7),
    ("SELECT 1.5 + LEFT('2', 1) + '4' FROM dbo.s", 7.5),
])
def test_a_number_in_the_chain_adds(engine, sql, want):
    assert float(first(engine, sql)) == want


def test_text_that_isnt_a_number_stops_with_tsqls_error(engine):
    with pytest.raises(Exception, match="Conversion failed when converting the varchar value 'x' to data type int"):
        engine.execute("SELECT 1 + LEFT('2', 1) + 'x' FROM dbo.s", dialect="tsql")


@pytest.fixture(scope="module")
def numbers(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("plus_numbers") / "app" / "local-data")
    engine = local.engine(local.create("PlusNumbers")["id"])
    engine.execute("CREATE TABLE dbo.t (a VARCHAR(10), n VARCHAR(10), i INT)", dialect="tsql")
    engine.execute("INSERT INTO dbo.t VALUES ('abc', NULL, 2)", dialect="tsql")
    yield engine
    local.close_all()


@pytest.mark.parametrize("sql, want", [
    ("SELECT ISNULL(LEFT(n, 1), '7') + 1 FROM dbo.t", 8),  # ISNULL's text, made a number for + 1
    ("SELECT ('5' + LEFT('7', 1)) + 1 FROM dbo.t", 58),  # the bracketed + joins text, then '57' + 1
    ("SELECT ('5' + LEFT(a, 0)) + i FROM dbo.t", 7),
    ("SELECT ('7' + NULL) + 1 FROM dbo.t", None),
    ("SELECT ('[' + LEFT(a, 1)) + ']' FROM dbo.t", "[a]"),
])
def test_text_from_a_chain_or_isnull_meets_a_number_as_tsql_gives(numbers, sql, want):
    assert first(numbers, sql) == want


@pytest.mark.parametrize("sql, value", [
    ("SELECT ISNULL(LEFT(a, 1), 'q') + 1 FROM dbo.t", "a"),
    ("SELECT (LEFT(a, 1) + 'x') + i FROM dbo.t", "ax"),
])
def test_text_that_isnt_a_number_stops_with_msg_245(numbers, sql, value):
    with pytest.raises(Exception) as caught:
        first(numbers, sql)
    assert str(caught.value).startswith(
        f"Msg 245, Level 16: Conversion failed when converting the varchar value '{value}' to data type int.")
