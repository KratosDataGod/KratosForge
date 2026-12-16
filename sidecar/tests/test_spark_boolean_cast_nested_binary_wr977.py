"""WR-977: casts to a boolean that Spark reads differently from DuckDB.

- Text inside an array, map or struct cast to a boolean is trimmed first, as Spark trims text it casts to a boolean on
  its own (WR-975): CAST(array(' true') AS ARRAY<BOOLEAN>) is [true]. Here Spark SQL silently answered NULL and
  Databricks SQL stopped with CAST_INVALID_INPUT.
- A binary value cast to a boolean is refused by name, as Spark refuses it in every mode (CAST_WITHOUT_SUGGESTION).
  Spark SQL here silently answered NULL, and Databricks SQL stopped with DuckDB's own error.

Answers are Spark 3.5.5's, with ANSI off (Spark SQL) and on (Databricks SQL)."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

DIALECTS = ("spark", "databricks")

SPARK = [
    ('spark', "CAST(CAST(array(' true', 'no ', NULL) AS ARRAY<BOOLEAN>) AS STRING)",
     ['[true, false, null]']),
    ('databricks', "CAST(CAST(array(' true', 'no ', NULL) AS ARRAY<BOOLEAN>) AS STRING)",
     ['[true, false, null]']),
    ('spark', "CAST(CAST(array(array(' 1'), NULL) AS ARRAY<ARRAY<BOOLEAN>>) AS STRING)",
     ['[[true], null]']),
    ('databricks', "CAST(CAST(array(array(' 1'), NULL) AS ARRAY<ARRAY<BOOLEAN>>) AS STRING)",
     ['[[true], null]']),
    ('spark', "CAST(CAST(map(' t', ' f') AS MAP<STRING, BOOLEAN>) AS STRING)",
     ['{ t -> false}']),
    ('databricks', "CAST(CAST(map(' t', ' f') AS MAP<STRING, BOOLEAN>) AS STRING)",
     ['{ t -> false}']),
    ('databricks', "CAST(CAST(map(' t', 'f') AS MAP<BOOLEAN, BOOLEAN>) AS STRING)",
     ['{true -> false}']),
    ('spark', "CAST(CAST(named_struct('a', ' yes', 'b', 1) AS STRUCT<x: BOOLEAN, y: BIGINT>) AS STRING)",
     ['{true, 1}']),
    ('databricks', "CAST(CAST(named_struct('a', ' yes', 'b', 1) AS STRUCT<x: BOOLEAN, y: BIGINT>) AS STRING)",
     ['{true, 1}']),
    ('spark', "CAST(CAST(split(' true, no', ',') AS ARRAY<BOOLEAN>) AS STRING)",
     ['[true, false]']),
    ('databricks', "CAST(CAST(split(' true, no', ',') AS ARRAY<BOOLEAN>) AS STRING)",
     ['[true, false]']),
    ('spark', "CAST(CAST(a AS ARRAY<BOOLEAN>) AS STRING) FROM VALUES (array(' y', 'n ')), (NULL) AS t(a)",
     ['[true, false]', None]),
    ('databricks', "CAST(CAST(a AS ARRAY<BOOLEAN>) AS STRING) FROM VALUES (array(' y', 'n ')), (NULL) AS t(a)",
     ['[true, false]', None]),
    ('spark', 'CAST(CAST(CAST(NULL AS ARRAY<STRING>) AS ARRAY<BOOLEAN>) AS STRING)',
     [None]),
    ('databricks', 'CAST(CAST(CAST(NULL AS ARRAY<STRING>) AS ARRAY<BOOLEAN>) AS STRING)',
     [None]),
    ('spark', "CAST(CAST(array(named_struct('a', ' t')) AS ARRAY<STRUCT<a: BOOLEAN>>) AS STRING)",
     ['[{true}]']),
    ('databricks', "CAST(CAST(array(named_struct('a', ' t')) AS ARRAY<STRUCT<a: BOOLEAN>>) AS STRING)",
     ['[{true}]']),
    ('spark', 'CAST(CAST(array(1, 0) AS ARRAY<BOOLEAN>) AS STRING)',
     ['[true, false]']),
    ('databricks', 'CAST(CAST(array(1, 0) AS ARRAY<BOOLEAN>) AS STRING)',
     ['[true, false]']),
    ('spark', "CAST(try_cast(array(' tru', ' y') AS ARRAY<BOOLEAN>) AS STRING)",
     ['[null, true]']),
    ('databricks', "CAST(try_cast(array(' tru', ' y') AS ARRAY<BOOLEAN>) AS STRING)",
     ['[null, true]']),
    ('spark', "CAST(CAST(array(' tru', ' y') AS ARRAY<BOOLEAN>) AS STRING)",
     ['[null, true]']),
    ('spark', 'CAST(CAST(CAST(NULL AS STRUCT<a: STRING>) AS STRUCT<a: BOOLEAN>) AS STRING)',
     [None]),
    ('databricks', 'CAST(CAST(CAST(NULL AS STRUCT<a: STRING>) AS STRUCT<a: BOOLEAN>) AS STRING)',
     [None]),
]


@pytest.fixture(scope="module")
def session():
    opened = local_sql.DuckDBSession(SessionConfig("nb"))
    yield opened
    opened.close()


def _rows(session, text: str, dialect: str) -> object:
    result = session.execute(CellRequest(f"SELECT {text}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue"))
    return [None if row[0] is None else str(row[0]) for row in output.get("rows")]


@pytest.mark.parametrize(("dialect", "text", "want"), SPARK)
def test_text_inside_a_nested_cast_reads_as_the_boolean_spark_gives(session, dialect: str, text: str, want) -> None:
    assert _rows(session, text, dialect) == want


@pytest.mark.parametrize(("text", "shown"), [("CAST(array(' tru', ' y') AS ARRAY<BOOLEAN>)", "' tru'"),
                                             ("CAST(named_struct('a', ' x') AS STRUCT<a: BOOLEAN>)", "' x'")])
def test_text_that_is_still_no_boolean_stops_in_databricks_naming_it_as_written(session, text: str, shown: str) -> None:
    answer = _rows(session, text, "databricks")
    assert isinstance(answer, str) and "[CAST_INVALID_INPUT]" in answer and shown in answer, answer
    assert _rows(session, text, "spark")[0].startswith(("[None", "{'a': None}")), text


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("text", ["try(CAST(array(' y') AS ARRAY<BOOLEAN>))", "size(CAST(array(' y', ' n') AS ARRAY<BOOLEAN>))",
                                  "CAST(array(' y') AS ARRAY<BOOLEAN>)[0]"])
def test_a_nested_cast_reads_as_spark_where_it_is_read(session, dialect: str, text: str) -> None:
    assert _rows(session, text, dialect) in (["[True]"], ["2"], ["True"])


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("text", ["CAST(X'74727565' AS BOOLEAN)", "try_cast(X'31' AS BOOLEAN)",
                                  "CAST(b AS BOOLEAN) FROM VALUES (X'31') AS t(b)", "boolean(unhex('01'))"])
def test_binary_cast_to_a_boolean_is_refused_by_name(session, dialect: str, text: str) -> None:
    answer = _rows(session, text, dialect)
    assert isinstance(answer, str) and "[DATATYPE_MISMATCH.CAST_WITHOUT_SUGGESTION]" in answer, answer
    assert "regexp_replace" not in answer


@pytest.mark.parametrize("dialect", DIALECTS)
def test_nested_casts_grow_the_sql_linearly(session, dialect: str) -> None:
    def size(depth: int) -> int:
        query, kind = "a", "STRING"
        for _ in range(depth):
            kind = f"ARRAY<{kind}>"
            query = f"array({query})"
        target = kind.replace("STRING", "BOOLEAN")
        return len(session._sql(f"SELECT CAST({query} AS {target}) FROM VALUES (' true') AS t(a)", dialect))
    sizes = [size(d) for d in (2, 4, 6)]
    assert sizes[2] - sizes[1] <= 1.5 * (sizes[1] - sizes[0]) + 50, sizes


@pytest.mark.parametrize(("dialect", "text"), [
    ("spark", "CAST(map(' true', 1) AS MAP<BOOLEAN, INT>)"),
    ("spark", "try_cast(map(' true', 1) AS MAP<BOOLEAN, INT>)"),
    ("databricks", "try_cast(map(' true', 1) AS MAP<BOOLEAN, INT>)"),
    ("spark", "CAST(array(map(' t', 1)) AS ARRAY<MAP<BOOLEAN, INT>>)"),
])
def test_text_map_keys_cast_to_booleans_are_refused_where_spark_refuses_them(session, dialect: str, text: str) -> None:
    # Spark's Cast.canCast refuses a cast that could make a key NULL with ANSI off and in try_cast (forceNullable)
    answer = _rows(session, text, dialect)
    assert isinstance(answer, str) and "[DATATYPE_MISMATCH.CAST_WITHOUT_SUGGESTION]" in answer and "keys" in answer, answer


@pytest.mark.parametrize(("text", "want"), [
    ("CAST(CAST(map(' true', 1) AS MAP<BOOLEAN, INT>) AS STRING)", ["{true -> 1}"]),
    ("CAST(CAST(array(map(' t', 1)) AS ARRAY<MAP<BOOLEAN, INT>>) AS STRING)", ["[{true -> 1}]"]),
])
def test_text_map_keys_cast_to_booleans_in_databricks_sql(session, text: str, want: list) -> None:
    assert _rows(session, text, "databricks") == want


@pytest.mark.parametrize("dialect", DIALECTS)
@pytest.mark.parametrize("text", ["CAST(array(X'74') AS ARRAY<BOOLEAN>)", "try_cast(array(X'74') AS ARRAY<BOOLEAN>)",
                                  "CAST(named_struct('a', X'01') AS STRUCT<a: BOOLEAN>)",
                                  "CAST(map(1, X'01') AS MAP<INT, BOOLEAN>)"])
def test_binary_inside_an_array_map_or_struct_cast_to_a_boolean_is_refused_by_name(session, dialect: str,
                                                                                    text: str) -> None:
    answer = _rows(session, text, dialect)
    assert isinstance(answer, str) and "[DATATYPE_MISMATCH.CAST_WITHOUT_SUGGESTION]" in answer and "binary" in answer, \
        answer


@pytest.mark.parametrize("dialect", DIALECTS)
def test_nested_struct_casts_grow_the_sql_linearly(session, dialect: str) -> None:
    def size(depth: int) -> int:
        source, target = "' t'", "BOOLEAN"
        for _ in range(depth):
            source, target = f"named_struct('a', {source})", f"STRUCT<a: {target}>"
        return len(session._sql(f"SELECT CAST({source} AS {target})", dialect))
    sizes = [size(d) for d in (2, 4, 6)]
    assert sizes[2] - sizes[1] <= 1.5 * (sizes[1] - sizes[0]) + 50, sizes
