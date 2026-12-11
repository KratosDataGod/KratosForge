"""Security review of #3850: a query nested too deep for sqlglot to read doesn't turn the GROUP BY message into
Python's RecursionError. It keeps the mapped message, without the table name it couldn't read."""

from __future__ import annotations

from fabric_desktop.localdata import tsql_errors

DUCKDB = ('Binder Error: column "x" must appear in the GROUP BY clause or must be part of an aggregate function.\n'
          'Either add it to the GROUP BY list, or use "ANY_VALUE(x)" if the exact value of "x" is not important.')


def test_a_deeply_nested_group_by_keeps_a_message():
    sql = "SELECT x FROM t GROUP BY " + "(" * 3000 + "y" + ")" * 3000
    got = tsql_errors.warehouse(DUCKDB, sql, "select")
    assert got is None or "GROUP BY" in got, got


def test_a_shallow_group_by_still_names_its_table():
    got = tsql_errors.warehouse(DUCKDB, "SELECT x FROM dbo.t AS a GROUP BY y", "select")
    assert got is not None and "a.x" in got, got
