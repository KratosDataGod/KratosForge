"""Snowflake lines merged with #4047 (WR-1040..1043) that no test reached (WR-1017): a VARIANT in parentheses given
to an ARRAY function is still read as the array it holds (SFX-089), and INSERT OVERWRITE with a column list counts
the columns of a query in parentheses or a subquery (SFX-090)."""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf

T = "(SELECT PARSE_JSON('{\"tags\":[\"vip\",\"new\"],\"obj\":{\"k\":1}}') v) t"


def _con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    snowflake_udf.register(con)
    return con


def _value(expr: str) -> object:
    translation = sf.translate(f"SELECT {expr} FROM {T}")
    assert translation.runnable, translation.first_refusal()
    return _con().execute(translation.duckdb_sql).fetchall()[0][0]


@pytest.mark.parametrize("expr, want", [
    ("ARRAY_CONTAINS('vip'::VARIANT, (v:tags))", True),
    ("ARRAY_CONTAINS('x'::VARIANT, ((v:tags)))", False),
    ("ARRAY_SIZE(ARRAY_SLICE((v:tags), 0, 1))", 1),
])
def test_a_variant_in_parentheses_is_read_as_its_array(expr, want) -> None:
    assert _value(expr) == want


def test_a_variant_object_in_parentheses_stops_by_name() -> None:
    translation = sf.translate(f"SELECT ARRAY_CONTAINS('k'::VARIANT, (v:obj)) FROM {T}")
    assert translation.runnable, translation.first_refusal()
    with pytest.raises(duckdb.Error, match="SFN-088"):
        _con().execute(translation.duckdb_sql).fetchall()


SETUP = ("CREATE TABLE t (a INT NOT NULL, b STRING DEFAULT 'd', c INT);"
         "INSERT INTO t VALUES (1, 'x', 5), (2, 'y', 6);")


@pytest.mark.parametrize("code, want", [
    ("INSERT OVERWRITE INTO t (a, c) (SELECT a + 1, 7 FROM t)", [(2, "d", 7), (3, "d", 7)]),
    ("INSERT OVERWRITE INTO t (a, c) ((SELECT 4, 8) UNION ALL (SELECT 5, 9))", [(4, "d", 8), (5, "d", 9)]),
])
def test_insert_overwrite_counts_the_columns_of_a_query_in_parentheses(code, want) -> None:
    con = _con()
    con.execute(sf.translate(SETUP).duckdb_sql)
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    con.execute(translation.duckdb_sql)
    assert con.execute("SELECT * FROM t ORDER BY a").fetchall() == want


@pytest.mark.parametrize("code, why", [
    ("INSERT OVERWRITE INTO t (a, c) (SELECT * FROM t)", "aren't plain"),
    ("INSERT OVERWRITE INTO t (a, c) (SELECT 1, 2, 3)", "names 2 columns and the query gives 3"),
])
def test_a_column_list_needs_a_parenthesized_query_of_its_width(code, why) -> None:
    translation = sf.translate(code)
    assert not translation.runnable and [n.id for n in translation.statements[0].notes] == ["SFN-020"]
    assert why in translation.first_refusal()
