"""sql.py at the lines this week's Databricks SQL and boolean-cast commits changed (docs/quality/mutation/batch-846.md).

Inside try(), Databricks SQL's next_day, make_date and a cast of binary to a boolean are written without the ERROR()
that stops them elsewhere, since DuckDB 2's TRY refuses a volatile ERROR(); DuckDB 1.5's TRY swallows it, so the
answers alone can't tell. And text inside a map's array values, or a struct's array field, cast to booleans is trimmed
as Spark trims it, each level of the cast with its own lambda name. The rest pins the boolean and FLOAT cast helpers'
defaults and their answers for types that don't line up."""

from __future__ import annotations

import re

import duckdb
import pytest
from sqlglot import exp

from fabric_desktop import sql
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

_STOPS = {"next_day": "ILLEGAL_DAY_OF_WEEK", "make_date": "DATETIME_FIELD_OUT_OF_BOUNDS", "binary": "A binary value"}


def _written(query: str) -> str:
    """The DuckDB SQL the Databricks SQL path writes for ``query``."""
    return sql.duckdb_sql(local_sql._databricks(query)[0])


@pytest.mark.parametrize(("kind", "call"), [
    ("next_day", "next_day(DATE'2024-01-01', 'bogus')"),
    ("make_date", "make_date(2023, 2, 30)"),
    ("binary", "CAST(X'01' AS BOOLEAN)"),
])
def test_inside_try_the_call_is_written_without_its_error(kind: str, call: str) -> None:
    assert _STOPS[kind] in _written(f"SELECT {call}")
    assert _STOPS[kind] not in _written(f"SELECT try({call})")
    # try() further up still counts: the walk goes past the call's own parent
    assert _STOPS[kind] not in _written(f"SELECT try(coalesce({call}, NULL))")


@pytest.fixture(scope="module")
def session():
    opened = local_sql.DuckDBSession(SessionConfig("nb"))
    yield opened
    opened.close()


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize(("text", "want"), [
    ("CAST(map('a', array(' true', 'no ')) AS MAP<STRING, ARRAY<BOOLEAN>>)", "[('a', [True, False])]"),
    ("CAST(named_struct('a', array(' y', 'f ')) AS STRUCT<a: ARRAY<BOOLEAN>>)", "{'a': [True, False]}"),
])
def test_text_in_a_maps_array_values_or_a_structs_array_field_is_trimmed(session, dialect: str, text: str,
                                                                          want: str) -> None:
    result = session.execute(CellRequest(f"SELECT {text}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output.get("evalue")
    assert str(output["rows"][0][0]) == want


def test_a_boolean_cast_refuses_binary_unless_told_not_to() -> None:
    """The DataFrame API's cast("boolean") (spark_compat) calls spark_boolean_cast with no refuse_binary, so
    binary is refused there by default, as Spark refuses it in every mode."""
    con = duckdb.connect()
    try:
        refused = sql.spark_boolean_cast("v", "legacy")
        with pytest.raises(duckdb.Error, match=re.escape("A binary value cannot be cast to a boolean")):
            con.execute(f"SELECT {refused} FROM (SELECT unhex('01') AS v)").fetchall()
        allowed = sql.spark_boolean_cast("v", "legacy", refuse_binary=False)
        assert "BLOB" not in allowed
        assert con.execute(f"SELECT {refused} FROM (SELECT ' true' AS v)").fetchall() == [(True,)]
    finally:
        con.close()


@pytest.mark.parametrize(("source", "to"), [(None, "BOOLEAN"), (None, "ARRAY<BOOLEAN>"), ("VARCHAR", None)])
def test_no_type_on_either_side_reads_no_text_as_a_boolean(source: str | None, to: str | None) -> None:
    built = [exp.DataType.build(t) if t else None for t in (source, to)]
    assert sql._text_to_boolean(*built) is False


@pytest.mark.parametrize("text", ["abc", "1e", "--1"])
def test_a_number_literal_python_cant_read_is_not_past_a_floats_range(text: str) -> None:
    assert sql._past_float(exp.Literal(this=text, is_string=False)) is False


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize(("text", "want"), [
    # a field name with a quote in the target struct is written doubled in the struct's SQL
    ("CAST(named_struct('a', ' y') AS STRUCT<`b'c`: BOOLEAN>).`b'c`", True),
    # a decimal cast to a DOUBLE stays exact: only a DOUBLE cast to a FLOAT is read as Java's d2f (a FLOAT
    # would round 16777217 to 16777216)
    ("CAST(CAST(16777217 AS DECIMAL(20,0)) AS DOUBLE)", 16777217.0),
    # only a boolean cast trims text written in the query
    ("CAST(' yes' AS STRING)", " yes"),
    ("hex(CAST(' true' AS BINARY))", "2074727565"),
])
def test_casts_beside_the_boolean_and_float_rewrites(session, dialect: str, text: str, want: object) -> None:
    result = session.execute(CellRequest(f"SELECT {text}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output.get("evalue")
    assert output["rows"][0][0] == want


def test_types_that_dont_line_up_read_no_text_as_a_boolean() -> None:
    struct, array = exp.DataType.build("STRUCT<a VARCHAR>"), exp.DataType.build("ARRAY<BOOLEAN>")
    assert sql._text_to_boolean(struct, array) is False
    assert sql._text_to_boolean(exp.DataType.build("ARRAY<VARCHAR>"), exp.DataType.build("ARRAY<INT>")) is False
    assert sql.text_key_to_boolean(struct, array) is False
    assert sql.text_key_to_boolean(None, array) is False


def test_only_a_number_literal_can_be_past_a_floats_range() -> None:
    assert sql._past_float(exp.Literal.string("1e39")) is False
    assert sql._past_float(exp.column("x")) is False
    assert sql._past_float(exp.Literal.number("1e39")) is True
