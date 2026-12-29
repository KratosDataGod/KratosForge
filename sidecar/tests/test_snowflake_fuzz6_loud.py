"""WR-1078 (fuzz round 6): forms that stopped with a raw DuckDB error now answer as Snowflake does, or stop by
name with what to write. ARRAY_CONSTRUCT(1, 2.5, TRUE) was a binder error (and [1, TRUE] gave [1, 1]); PARSE_JSON
written to an ARRAY column stopped ("Cannot read a value of type VARIANT from a json file"); TO_DATE of a number
was a catalog error; DATEADD by 1.5 was a parser error."""

from __future__ import annotations

import datetime

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf


def _con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    snowflake_udf.register(con)
    return con


@pytest.mark.parametrize("expression, want", [
    ("ARRAY_CONSTRUCT(1, 2.5, TRUE)::VARCHAR", "[1,2.5,true]"),
    ("ARRAY_CONSTRUCT(1, TRUE)::VARCHAR", "[1,true]"),
    ("ARRAY_SIZE(ARRAY_CONSTRUCT('a', FALSE, NULL))", 3),
    ("ARRAY_CONSTRUCT(TRUE, FALSE)::VARCHAR", "[true,false]"),
])
def test_an_array_of_booleans_beside_other_values_keeps_each(expression: str, want: object) -> None:
    translation = sf.translate(f"SELECT {expression}")
    assert translation.runnable, translation.first_refusal()
    assert _con().execute(translation.duckdb_sql).fetchall() == [(want,)]


def test_a_variant_written_to_an_array_column_is_cast_to_array() -> None:
    code = """CREATE TABLE t (k INT, v ARRAY);
    INSERT INTO t SELECT 1, PARSE_JSON('[1,"a"]');
    INSERT INTO t VALUES (2, PARSE_JSON('[3]'));
    INSERT INTO t (v, k) SELECT PARSE_JSON('[]'), 3;
    UPDATE t SET v = PARSE_JSON('[9]') WHERE k = 3;
    SELECT k, v::VARCHAR, ARRAY_SIZE(v) FROM t ORDER BY k"""
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    assert _con().execute(translation.duckdb_sql).fetchall() == [(1, '[1,"a"]', 2), (2, "[3]", 1), (3, "[9]", 1)]


def test_a_variant_that_isnt_an_array_written_to_an_array_column_stops_by_name() -> None:
    translation = sf.translate("CREATE TABLE t (v ARRAY); INSERT INTO t SELECT PARSE_JSON('{\"a\": 1}')")
    with pytest.raises(duckdb.Error, match="SFN-088"):
        _con().execute(translation.duckdb_sql)


@pytest.mark.parametrize("code, refusal", [
    ("SELECT TO_DATE(20240131)", "TO_DATE of a number"),
    ("SELECT TRY_TO_DATE(5)", "TO_DATE of a number"),
    ("SELECT DATEADD(day, 1.5, CURRENT_DATE)", "DATEADD by a fraction"),
    ("SELECT TIMEADD(hour, -0.5, CURRENT_TIMESTAMP)", "DATEADD by a fraction"),
    ("SELECT DATEADD(day, 1e20, CURRENT_DATE)", "DATEADD by a fraction"),  # whole, but past a DOUBLE's 2^53
    ("SELECT DATEADD(day, -9007199254740992.0, CURRENT_DATE)", "DATEADD by a fraction"),
])
def test_forms_duckdb_cant_take_stop_by_name(code: str, refusal: str) -> None:
    translation = sf.translate(code)
    assert not translation.runnable
    assert refusal in translation.first_refusal()


@pytest.mark.parametrize("amount, want", [("-1.0", datetime.date(2023, 12, 31)), ("1e1", datetime.date(2024, 1, 11)),
                                          ("2", datetime.date(2024, 1, 3))])
def test_a_whole_number_written_with_a_point_is_added(amount: str, want: datetime.date) -> None:
    translation = sf.translate(f"SELECT DATEADD(day, {amount}, '2024-01-01'::DATE)")
    assert translation.runnable, translation.first_refusal()
    assert _con().execute(translation.duckdb_sql).fetchall() == [(want,)]
