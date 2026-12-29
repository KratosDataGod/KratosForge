"""Mutation batch 860: WR-748's % with a float and its TOP refusals in localdata/tsql.py
(docs/quality/mutation/batch-860.md). T-SQL's modulo takes integers, money and numeric only
(language-elements/modulo-transact-sql), and DELETE, UPDATE or INSERT TOP (n) changes any n rows."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData

_FLOAT = "% takes integers and decimals, and one side here is a float"


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("tsqlmod") / "app" / "local-data")
    yield local.engine(local.create("Modulo")["id"])
    local.close_all()


@pytest.mark.parametrize("sql", ["SELECT 5 % (1 + 2e0)", "SELECT 5 % (2e0 + 1)", "SELECT (1 + 2e0) % 5"])
def test_a_float_on_one_side_of_a_sum_is_a_float(engine, sql):
    """A float anywhere in + - * / makes the whole a float, so % refuses it as T-SQL does."""
    with pytest.raises(ValueError, match=_FLOAT):
        engine.execute(sql, dialect="tsql")


def test_text_with_an_e_in_it_is_not_a_written_float(engine):
    """'e' is text, not a number written as 2e0: T-SQL converts it to an int for %, and that fails."""
    with pytest.raises(Exception, match=r"Msg 245, Level 16: Conversion failed when converting the varchar value "
                                        r"'e' to data type int\.") as caught:
        engine.execute("SELECT 7 % 'e'", dialect="tsql")
    assert _FLOAT not in str(caught.value)
    assert engine.execute("SELECT 7 % '3'", dialect="tsql")["rows"] == [[1]]


@pytest.mark.parametrize("sql, verb, advice, not_advice", [
    ("INSERT TOP (1) INTO dbo.wr748_rows SELECT a FROM dbo.wr748_rows", "INSERT",
     "Name the rows you mean, with INSERT ... SELECT TOP (n) ... ORDER BY ....", "WHERE id IN"),
    ("DELETE TOP (1) FROM dbo.wr748_rows", "DELETE",
     "Name the rows you mean with a WHERE, such as WHERE id IN (SELECT TOP (n) id FROM ... ORDER BY ...).",
     "INSERT ... SELECT"),
    ("UPDATE TOP (1) dbo.wr748_rows SET a = 9", "UPDATE",
     "Name the rows you mean with a WHERE, such as WHERE id IN (SELECT TOP (n) id FROM ... ORDER BY ...).",
     "INSERT ... SELECT"),
])
def test_each_top_refusal_says_how_to_name_the_rows(engine, sql, verb, advice, not_advice):
    """An INSERT names its rows with SELECT TOP (n) ... ORDER BY; a DELETE or UPDATE with a WHERE."""
    engine.execute("CREATE TABLE dbo.wr748_rows (a INT);\nINSERT INTO dbo.wr748_rows VALUES (1), (2);",
                   dialect="tsql")
    try:
        with pytest.raises(ValueError, match=rf"^This T-SQL can't be run on the local engine: {verb} TOP \(n\)") as e:
            engine.execute(sql, dialect="tsql")
        assert str(e.value).endswith(advice)
        assert not_advice not in str(e.value)
        assert engine.execute("SELECT a FROM dbo.wr748_rows ORDER BY a", dialect="tsql")["rows"] == [[1], [2]]
    finally:
        engine.execute("DROP TABLE dbo.wr748_rows", dialect="tsql")
