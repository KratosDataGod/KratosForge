"""Fuzz round 8c, Databricks SQL's from_json (answers are PySpark 3.5.5's with ANSI on).

WR-1214: to_json of a from_json result wrote NULL fields ({"a":null,"b":1}, Spark {"b":1}) and dropped a decimal's
trailing zeros ({"h":1.5}, Spark {"h":1.50}). from_json's error() branches left its type unknown, so to_json kept
DuckDB's own writing; the result is now cast to the schema's type.

WR-1215: an array element that fails to read made only that element NULL ([1,null]); Spark makes the whole array
NULL, as Spark SQL here already did.

R8C-S5 (found with Local engine; it showed in Databricks once WR-1214 typed from_json): to_json and typeof wrote a
struct's field names in lower case ({"a":9}, Spark {"A":9}). The types were worked out on a copy that sqlglot's
qualify lowercases; a struct's field names now keep their case there.

WR-1216: typeof of a struct or map was refused in a SQL cell (it ran in a notebook's spark.sql), and a decimal
literal inside one was typed as a double: typeof(named_struct('a', 1.5)) said struct<a:double> and
CAST(named_struct('a', 1.50) AS STRING) wrote {1.5}; Spark says decimal(2,1) and writes {1.50}."""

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


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
@pytest.mark.parametrize("code, want", [
    # R8C-S5
    ("""to_json(from_json('{"A":9,"a b":7}', 'A INT'))""", ['{"A":9}']),
    ("""to_json(from_json('{"Ab":9}', 'Ab INT, `X y` STRING')), typeof(from_json('{"Ab":9}', 'Ab INT'))""",
     ['{"Ab":9}', "struct<Ab:int>"]),
    ("to_json(named_struct('Ab', 1)), to_json(array(named_struct('Xy', 1.50))), to_json(map('K', named_struct('Q', 1)))",
     ['{"Ab":1}', '[{"Xy":1.50}]', '{"K":{"Q":1}}']),
    ("to_json(x), typeof(x), x.ab FROM (SELECT named_struct('Ab', 1) AS x)", ['{"Ab":1}', "struct<Ab:int>", "1"]),
    # WR-1216
    ("typeof(from_json('{\"b\":1}', 'a INT, b INT')), typeof(named_struct('a', 1, 'b', 'x')), typeof(map('k', 1))",
     ["struct<a:int,b:int>", "struct<a:int,b:string>", "map<string,int>"]),
    ("typeof(named_struct('a', 1.5)), typeof(map('k', 1.5)), typeof(array(named_struct('a', 1.5)))",
     ["struct<a:decimal(2,1)>", "map<string,decimal(2,1)>", "array<struct<a:decimal(2,1)>>"]),
    ("typeof(map('k', array(1))), typeof(struct(1, 'x')), typeof(named_struct('a', CAST(1 AS DECIMAL(5,2)), 'b', DATE'2024-01-01'))",
     ["map<string,array<int>>", "struct<col1:int,col2:string>", "struct<a:decimal(5,2),b:date>"]),
    (("typeof(named_struct('a', 0.5)), typeof(named_struct('a', 00.50)), typeof(named_struct('a', .5)), "
     "typeof(named_struct('a', 5.)), typeof(named_struct('a', -1.5)), typeof(map(1.5, 'x'))"),
     ["struct<a:decimal(1,1)>", "struct<a:decimal(2,2)>", "struct<a:decimal(1,1)>", "struct<a:decimal(1,0)>",
      "struct<a:decimal(2,1)>", "map<decimal(2,1),string>"]),
    (("typeof(named_struct('a', 1.5D)), typeof(named_struct('a', CAST(1 AS FLOAT))), typeof(named_struct('a', 2L)), "
     "typeof(named_struct('a', 1.5E0)), typeof(named_struct('a', 1.5BD))"),
     ["struct<a:double>", "struct<a:float>", "struct<a:bigint>", "struct<a:double>", "struct<a:decimal(2,1)>"]),
    (("CAST(named_struct('a', 1.50) AS STRING), CAST(array(0.10) AS STRING), CAST(map(1.50, 'x') AS STRING), "
     "CAST(named_struct('a', -1.50) AS STRING), CAST(named_struct('a', .5) AS STRING)"),
     ["{1.50}", "[0.10]", "{1.50 -> x}", "{-1.50}", "{0.5}"]),
])
def test_struct_types_as_spark_names_them(session, code, want, dialect):
    assert _row(session, code, dialect) == want


@pytest.mark.parametrize("dialect", ["databricks", "spark"])
@pytest.mark.parametrize("code, want", [
    (("to_json(named_struct('A', i, 'bC', s)), typeof(named_struct('A', i)), named_struct('A', i).a, "
     "CAST(named_struct('Ab', m) AS STRING) FROM t"), ['{"A":7,"bC":"é1"}', "struct<A:int>", "7", "{2.50}"]),
    ("typeof(named_struct('a', i * 1.5)), typeof(named_struct('a', 1.5 + 2.25)), typeof(array(i + 0.5)) FROM t",
     ["struct<a:decimal(13,1)>", "struct<a:decimal(4,2)>", "array<decimal(12,1)>"]),
    (("CAST(named_struct('a', i * 1.5) AS STRING), CAST(array(i + 0.5, 1) AS STRING), "
     "to_json(named_struct('a', i * 1.5)) FROM t"), ["{10.5}", "[7.5, 1.0]", '{"a":10.5}']),
    (("typeof(named_struct('a', coalesce(m, 1.5))), typeof(named_struct('a', if(i > 1, 1.5, 2))), "
     "CAST(named_struct('a', coalesce(i, 1.50)) AS STRING), typeof(named_struct('a', i, 'b', s)), "
     "typeof(map(s, m)) FROM t"),
     ["struct<a:decimal(10,2)>", "struct<a:decimal(11,1)>", "{7.00}", "struct<a:int,b:string>",
      "map<string,decimal(10,2)>"]),
])
def test_struct_types_over_a_table(table_session, code, want, dialect):
    assert _row(table_session, code, dialect) == want


@pytest.fixture(scope="module")
def table_session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE TABLE t AS SELECT 7 AS i, CAST(2.50 AS DECIMAL(10,2)) AS m, 'é1' AS s",
                                "sql", "spark"))
    yield session
    session.close()
