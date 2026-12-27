"""Fuzz round 8, loud family.

WR-1117: text and a number in ``-``, ``*``, ``/`` and ``%``. A number outranks text (data-type-precedence-transact-sql),
so the text is converted to the number's type, as ``+`` already did: ``7 / '2'`` is an int division, 3 (DuckDB gave
3.5), and ``s * 2`` of a text column no longer stops with DuckDB's Binder Error. Text with a decimal is refused by
name, since the decimal T-SQL converts the text to isn't given on Learn's pages.

WR-1118: a CASE, IIF or COALESCE of integers and decimals is a decimal wide enough for every value, in the arithmetic
around it. It was given the decimal branch's own size, so a bigint branch stopped with DuckDB's out-of-range error.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("wr1117") / "app" / "local-data")
    e = local.engine(local.create("Operands")["id"])
    e.execute("CREATE TABLE dbo.t (id INT, i INT, d DECIMAL(10,2), d2 DECIMAL(5,3), s VARCHAR(10), f FLOAT)",
              dialect="tsql")
    e.execute("INSERT INTO dbo.t VALUES (1, 7, 12.35, 1.005, '4', 7.0), (3, 2, 0.05, 0.125, '2', 2.0)", dialect="tsql")
    yield e
    local.close_all()


def rows(engine, sql):
    return [[str(v) if v is not None else None for v in r] for r in engine.execute(sql, dialect="tsql")["rows"]]


@pytest.mark.parametrize("sql, want", [
    ("SELECT 7 / '2'", [["3"]]),
    ("SELECT '9' / 2", [["4"]]),
    ("SELECT 5 / '2', 1", [["2", "1"]]),
    ("SELECT '9' - 2", [["7"]]),
    ("SELECT '9' % 4", [["1"]]),
    ("SELECT 3 * '4'", [["12"]]),
    ("SELECT i / '2' FROM dbo.t ORDER BY id", [["3"], ["1"]]),
    ("SELECT '9' / i FROM dbo.t ORDER BY id", [["1"], ["4"]]),
    ("SELECT s * 2 FROM dbo.t ORDER BY id", [["8"], ["4"]]),
    ("SELECT i / s FROM dbo.t ORDER BY id", [["1"], ["1"]]),
    ("SELECT s - 1 FROM dbo.t ORDER BY id", [["3"], ["1"]]),
    ("SELECT s % 3 FROM dbo.t ORDER BY id", [["1"], ["2"]]),
    ("SELECT SUM(i / '2') FROM dbo.t", [["4"]]),
    ("SELECT COUNT(*) FROM dbo.t WHERE i / '2' = 3", [["1"]]),
    ("SELECT f / s FROM dbo.t ORDER BY id", [["1.75"], ["1.0"]]),
    ("SELECT CAST(7 AS FLOAT) / '2'", [["3.5"]]),
    ("SELECT 7e0 / '2'", [["3.5"]]),
])
def test_text_with_a_number_is_converted_to_the_numbers_type(engine, sql, want):
    assert rows(engine, sql) == want


@pytest.mark.parametrize("sql, words", [
    ("SELECT i / '2.5' FROM dbo.t", "Conversion failed when converting the varchar value '2.5' to data type int."),
    ("SELECT 'x' * 2", "Conversion failed when converting the varchar value 'x' to data type int."),
    ("SELECT 7 / ''", "Divide by zero error encountered."),  # '' is 0 for an int, as in T-SQL
])
def test_text_that_isnt_a_whole_number_stops_as_in_t_sql(engine, sql, words):
    import re

    import duckdb
    with pytest.raises((ValueError, duckdb.Error), match=re.escape(words)):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql, op", [("SELECT d * s FROM dbo.t", "*"), ("SELECT 7.0 / '2'", "/"),
                                     ("SELECT '2' - 1.5", "-"), ("SELECT s % d FROM dbo.t", "%")])
def test_text_with_a_decimal_is_refused_by_name(engine, sql, op):
    with pytest.raises(ValueError, match=rf"\{op} of text and a decimal isn't mapped yet.*CAST the text to the DECIMAL"):
        engine.execute(sql, dialect="tsql")


def test_null_with_a_number_is_left_alone(engine):
    assert rows(engine, "SELECT NULL * 2, 2 - NULL") == [[None, None]]


@pytest.mark.parametrize("sql", ["SELECT NULL * '3'", "SELECT '3' * NULL", "SELECT NULL / '3'", "SELECT '3' - NULL",
                                 "SELECT NULL % s FROM dbo.t WHERE id = 1"])
def test_null_with_text_is_null(engine, sql):
    assert rows(engine, sql) == [[None]]


@pytest.mark.parametrize("sql, want", [
    ("SELECT 100.0 * (d - CASE WHEN id = 1 THEN CAST(3000000000 AS BIGINT) ELSE d2 END) FROM dbo.t WHERE id = 1",
     [["-299999998765.0000"]]),
    ("SELECT d - COALESCE(CAST(3000000000 AS BIGINT), d2) FROM dbo.t WHERE id = 1", [["-2999999987.650"]]),
    ("SELECT d - IIF(id = 1, 2000000000, d2) FROM dbo.t ORDER BY id", [["-1999999987.650"], ["-0.075"]]),
    ("SELECT d - CASE WHEN id = 1 THEN i ELSE d2 END FROM dbo.t ORDER BY id", [["5.350"], ["-0.075"]]),
    ("SELECT d - CASE WHEN id = 1 THEN NULL ELSE d2 END FROM dbo.t ORDER BY id", [[None], ["-0.075"]]),
])
def test_integers_and_decimals_in_one_case_are_a_decimal_that_holds_both(engine, sql, want):
    assert rows(engine, sql) == want


def test_isnull_keeps_its_first_values_type(engine):
    assert rows(engine, "SELECT d - ISNULL(d2, CAST(3000000000 AS BIGINT)) FROM dbo.t ORDER BY id") == [
        ["11.345"], ["-0.075"]]
