"""Fuzz round 8c, Databricks SQL's from_json (answers are PySpark 3.5.5's with ANSI on).

WR-1214: to_json of a from_json result wrote NULL fields ({"a":null,"b":1}, Spark {"b":1}) and dropped a decimal's
trailing zeros ({"h":1.5}, Spark {"h":1.50}). from_json's error() branches left its type unknown, so to_json kept
DuckDB's own writing; the result is now cast to the schema's type.

WR-1215: an array element that fails to read made only that element NULL ([1,null]); Spark makes the whole array
NULL, as Spark SQL here already did."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _row(session, code, dialect="databricks"):
    result = session.execute(CellRequest(f"SELECT {code}", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output
    return [str(v) if v is not None else None for v in output["rows"][0]]


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
@pytest.mark.parametrize("code, want", [
    # WR-1214
    ("""to_json(from_json('{"b":1}', 'a INT, b INT'))""", ['{"b":1}']),
    ("""to_json(from_json('{"h":1.50}', 'h DECIMAL(5,2)'))""", ['{"h":1.50}']),
    ("""to_json(from_json('{"a":{"x":null,"y":2},"b":[1,null]}', 'a STRUCT<x: INT, y: INT>, b ARRAY<INT>'))""",
     ['{"a":{"y":2},"b":[1,null]}']),
    (("""to_json(from_json('{"a":{"x":"y"},"c":2}', 'a STRUCT<x: INT>, c INT')), """
     """to_json(from_json('{"a":"str","c":2}', 'a STRUCT<x: INT>, c INT')), """
     """to_json(from_json('{"a":"x","c":2}', 'a INT, c INT'))"""), ['{"a":{},"c":2}', '{"c":2}', '{"c":2}']),
    # WR-1215
    ("""to_json(from_json('{"b":[1,2,{"c":"x"}]}', 'b ARRAY<INT>'))""", ["{}"]),
    ("""to_json(from_json('[1,{"a":3}]', 'ARRAY<INT>'))""", [None]),
    ("""to_json(from_json('{"a":[{"b":1}]}', 'a ARRAY<ARRAY<INT>>'))""", ["{}"]),
    (("""to_json(from_json('{"b":[1,"2",3]}', 'b ARRAY<INT>')), to_json(from_json('{"b":[1,1.5]}', 'b ARRAY<INT>')), """
     """to_json(from_json('{"b":[1,3000000000]}', 'b ARRAY<INT>')), """
     """to_json(from_json('{"b":[1,null],"c":2}', 'b ARRAY<INT>, c INT'))"""), ["{}", "{}", "{}", '{"b":[1,null],"c":2}']),
    (("""to_json(from_json('{"b":[1,{"x":1}],"c":2}', 'b ARRAY<INT>, c INT')), """
     """to_json(from_json('{"a":[{"b":"x"},{"b":2}]}', 'a ARRAY<STRUCT<b: INT>>')), """
     """to_json(from_json('{"a":[1,{"b":2}]}', 'a ARRAY<STRUCT<b: INT>>'))"""), ['{"c":2}', '{"a":[{},{"b":2}]}', "{}"]),
    (("""to_json(from_json('[1,"2"]', 'ARRAY<INT>')), to_json(from_json('[1,null,2]', 'ARRAY<INT>')), """
     """to_json(from_json('[[1],[2,"x"]]', 'ARRAY<ARRAY<INT>>')), to_json(from_json('{"a":[1.5,"x"]}', 'a ARRAY<DOUBLE>'))"""),
     [None, "[1,null,2]", None, "{}"]),
    (("""to_json(from_json('{"a":["2024-01-02","x"]}', 'a ARRAY<DATE>')), """
     """to_json(from_json('{"a":[true,1]}', 'a ARRAY<BOOLEAN>'))"""), ["{}", "{}"]),
])
def test_from_json_reads_as_spark_does(session, code, want, dialect):
    assert _row(session, code, dialect) == want
