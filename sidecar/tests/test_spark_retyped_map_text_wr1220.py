"""An array of maps retyped to text is cast to STRING as Spark writes maps (WR-1220, mutation batch 884; answers
are PySpark 3.5.5's).

array() of a map of doubles and a map of text is array<map<..., string>>, and spark_coercion rewrites the first map
entry by entry. sqlglot can't type MAP_FROM_ENTRIES, so a CAST of the array to STRING fell back to DuckDB's map text,
[{1=1.5}, {2=a}]; the rewritten map is now cast to its own type, and the text is Spark's, [{1 -> 1.5}, {2 -> a}]."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

_DOUBLES = "CAST(map(1, 1.5D) AS MAP<INT, DOUBLE>)"
_TEXT = "CAST(map(2, 'a') AS MAP<INT, STRING>)"


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE OR REPLACE TEMP VIEW t AS SELECT 'x' AS s", "sql", "spark"))
    yield session
    session.close()


@pytest.mark.parametrize("code, want", [
    (f"CAST(array({_DOUBLES}, {_TEXT}) AS STRING)", "[{1 -> 1.5}, {2 -> a}]"),
    ("CAST(array(CAST(map(1.5D, 1) AS MAP<DOUBLE, INT>), CAST(map('a', 2) AS MAP<STRING, INT>)) AS STRING)",
     "[{1.5 -> 1}, {a -> 2}]"),
    (f"CAST(m AS STRING) FROM (SELECT array({_DOUBLES}, {_TEXT}) AS m)", "[{1 -> 1.5}, {2 -> a}]"),
    (f"CAST(array({_DOUBLES}, {_TEXT}, CAST(map(3, 2.5D) AS MAP<INT, DOUBLE>)) AS STRING)",
     "[{1 -> 1.5}, {2 -> a}, {3 -> 2.5}]"),
    (f"CAST(array(CAST(map(1, 0.1D) AS MAP<INT, DOUBLE>), {_TEXT})[0] AS STRING)", "{1 -> 0.1}"),
    (f"to_json(array({_DOUBLES}, {_TEXT}))", '[{"1":"1.5"},{"2":"a"}]'),
    (f"CAST(coalesce({_DOUBLES}, {_TEXT}) AS STRING)", "{1 -> 1.5}"),
    (f"CAST(array(CAST(map(1, DATE'2024-01-01') AS MAP<INT, DATE>), {_TEXT}) AS STRING)", "[{1 -> 2024-01-01}, {2 -> a}]"),
])
def test_retyped_maps_as_spark_writes_them(session, code, want):
    result = session.execute(CellRequest(f"SELECT {code}", "sql", "spark"))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output
    assert str(output["rows"][0][0]) == want
