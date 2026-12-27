"""WR-973: Databricks SQL's to_json writes its argument as Spark does, as Spark SQL's already did.

Databricks SQL kept DuckDB's own to_json: a timestamp was '2023-11-14 22:13:20+00' where Spark writes
'2023-11-14T22:13:20.000Z', a struct's NULL field was written as null where Spark leaves it out, a decimal lost its
scale's text and a double its E form. Each answer below is Spark 3.5.5's with ANSI on, in UTC. A value whose type
can't be worked out here, or that holds a VARIANT, still gets DuckDB's to_json, as before (those tests stay as
they were: tests/test_databricks_variant_table.py, tests/test_databricks_reverse_lambda.py)."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    opened = local_sql.DuckDBSession(SessionConfig("nb"))
    yield opened
    opened.close()


def _answer(session, text: str, dialect: str = "databricks") -> object:
    result = session.execute(CellRequest(f"SELECT {text}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    return output.get("rows")[0][0] if result.status == "ok" else "error: " + str(output.get("evalue"))


SPARK = [
    ("to_json(named_struct('a', timestamp_seconds(1700000000)))", '{"a":"2023-11-14T22:13:20.000Z"}'),
    ("to_json(named_struct('a', timestamp_seconds(CAST(NULL AS INT)), 'b', 1))", '{"b":1}'),
    ("to_json(named_struct('a', TIMESTAMP'2023-11-14 22:13:20'))", '{"a":"2023-11-14T22:13:20.000Z"}'),
    ("to_json(named_struct('a', CAST(NULL AS TIMESTAMP), 'b', 1))", '{"b":1}'),
    ("to_json(named_struct('a', CAST(NULL AS INT), 'b', 1))", '{"b":1}'),
    ("to_json(named_struct('a', timestamp_millis(1500)))", '{"a":"1970-01-01T00:00:01.500Z"}'),
    ("to_json(array(timestamp_seconds(1)))", '["1970-01-01T00:00:01.000Z"]'),
    ("to_json(map('k', timestamp_seconds(1)))", '{"k":"1970-01-01T00:00:01.000Z"}'),
    ("to_json(named_struct('a', make_date(2024, 1, 1), 'b', CAST(NULL AS DATE)))", '{"a":"2024-01-01"}'),
    ("to_json(named_struct('a', 1.50, 'b', CAST(1e10 AS DOUBLE), 'c', CAST('NaN' AS DOUBLE)))",
     '{"a":1.50,"b":1.0E10,"c":"NaN"}'),
    ("to_json(named_struct('a', CAST(NULL AS INT)), map('ignoreNullFields', 'false'))", '{"a":null}'),
    ("to_json(named_struct('t', TIMESTAMP'2024-01-01 10:00:00'), map('timestampFormat', 'yyyy/MM/dd'))",
     '{"t":"2024/01/01"}'),
    ("to_json(array(1, NULL, 3))", "[1,null,3]"),
    ("to_json(map('a', CAST(NULL AS INT)))", '{"a":null}'),
    ("to_json(named_struct('b', CAST('ab' AS BINARY)))", '{"b":"YWI="}'),
    ("to_json(array(named_struct('x', DATE'2024-02-29', 'y', CAST(NULL AS STRING))))", '[{"x":"2024-02-29"}]'),
    ("to_json(map(1, 'a', 2, 'b'))", '{"1":"a","2":"b"}'),
    ("to_json(named_struct('a', array(timestamp_seconds(1.25))))", '{"a":["1970-01-01T00:00:01.250Z"]}'),
]


@pytest.mark.parametrize(("text", "want"), SPARK)
def test_databricks_sql_writes_to_json_as_spark(session, text: str, want: str) -> None:
    assert _answer(session, text) == want


@pytest.mark.parametrize(("text", "want"), SPARK)
def test_spark_sql_answers_the_same(session, text: str, want: str) -> None:
    assert _answer(session, text, "spark") == want


def test_each_row_is_written_on_its_own(session) -> None:
    rows = session.execute(CellRequest(
        "SELECT to_json(named_struct('t', timestamp_seconds(s), 'n', n)) FROM VALUES (0, 'a'), (NULL, NULL) AS v(s, n)",
        "sql", "databricks"))
    assert rows.status == "ok"
    assert rows.outputs[-1]["rows"] == [['{"t":"1970-01-01T00:00:00.000Z","n":"a"}'], ["{}"]]


def test_a_variant_inside_keeps_duckdb_s_to_json(session) -> None:
    assert _answer(session, "to_json(CAST(array('1', '2') AS ARRAY<VARIANT>))") == '["1","2"]'


@pytest.mark.parametrize("value", ["INTERVAL '1' DAY", "INTERVAL '2' YEAR"])
def test_a_type_spark_writes_its_own_way_is_refused_as_in_spark_sql(session, value: str) -> None:
    # DuckDB's to_json wrote {"i":"1 day"}, where Databricks writes "INTERVAL '1' DAY": refused by name instead
    answer = _answer(session, f"to_json(named_struct('i', {value}))")
    assert isinstance(answer, str) and answer.startswith("error: to_json can't run on this PC") and "INTERVAL" in answer
