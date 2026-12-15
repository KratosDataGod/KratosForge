"""WR-970: timestamp_seconds, timestamp_millis and timestamp_micros inside a struct, map or array cast to STRING are
written as Spark writes a timestamp.

Their rewrite reads its argument once through a lambda, which sqlglot can't type, so a struct of one fell to DuckDB's
own text ({'a': '1970-01-01 00:00:01.5+00'}, a silent wrong answer) and a map of one did too. The rewrite is now typed
as Spark's timestamp. Answers are Spark 3.5.5's in UTC, with ANSI off (Spark SQL) and on (Databricks SQL)."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module", params=["spark", "databricks"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def answer(text: str) -> object:
        result = session.execute(CellRequest(f"SELECT {text}", "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        return output.get("rows")[0][0] if result.status == "ok" else "error: " + str(output.get("evalue"))
    yield answer
    session.close()


@pytest.mark.parametrize(("value", "want"), [
    ("named_struct('a', timestamp_seconds(1.5))", "{1970-01-01 00:00:01.5}"),
    ("map('k', timestamp_millis(1500))", "{k -> 1970-01-01 00:00:01.5}"),
    ("array(timestamp_micros(1500000))", "[1970-01-01 00:00:01.5]"),
    ("named_struct('a', timestamp_seconds(CAST(NULL AS INT)))", "{null}"),
    ("map('k', timestamp_seconds(1))", "{k -> 1970-01-01 00:00:01}"),
    ("array(array(timestamp_seconds(1704067200)))", "[[2024-01-01 00:00:00]]"),
    ("timestamp_seconds(1.5)", "1970-01-01 00:00:01.5"),
])
def test_a_timestamp_from_a_count_inside_is_written_as_in_spark(run, value, want):
    assert run(f"CAST({value} AS STRING)") == want


def test_it_still_compares_as_a_timestamp(run):
    assert run("timestamp_seconds(1.5) < TIMESTAMP'2024-01-01 00:00:00'") is True
