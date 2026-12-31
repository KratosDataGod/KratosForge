"""get_json_object of a JSON null, and of get_json_object, as Spark 3.5.3 answers them (WR-1308).

Spark writes a JSON null that is the whole document or an array's element as the text 'null' (an object's null
field is NULL); this PC gave NULL for each. get_json_object of get_json_object stopped with "Malformed JSON" on a
row that wasn't JSON, where Spark gives NULL, and its SQL now grows linearly with the nesting."""

from __future__ import annotations

import pytest

from fabric_desktop.engines.local_sql import DuckDBSession
from fabric_desktop.engines.contract import SessionConfig
from fabric_desktop.notebook import Kernel


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


@pytest.mark.parametrize(
    ("text", "path", "expected"),
    [
        ('{"e":[null]}', "$.e[0]", "null"),
        ("[null]", "$[0]", "null"),
        ("null", "$", "null"),
        ('{"e":null}', "$.e", None),
        ('[1,"x",{"y":2}]', "$[1]", "x"),
        ('[1,"x",{"y":2}]', "$[2]", '{"y":2}'),
        ('{"a":1}', "$", '{"a":1}'),
        ("[1]", "$[5]", None),
        ('"s"', "$", "s"),
    ],
)
def test_json_nulls_answer_as_spark(spark, text, path, expected):
    assert (
        spark.sql(f"SELECT get_json_object('{text}', '{path}')").collect()[0][0]
        == expected
    )


def test_nested_calls_skip_a_row_that_isnt_json(spark):
    rows = (
        "VALUES ('{\"a\":{\"b\":3}}'), ('bad'), ('{\"a\":\"x\"}'), ('[[null]]') AS t(j)"
    )
    got = spark.sql(
        f"SELECT get_json_object(get_json_object(j, '$.a'), '$.b') AS n, "
        f"get_json_object(get_json_object(j, '$[0]'), '$[0]') AS m FROM {rows}"
    ).collect()
    assert [tuple(r) for r in got] == [
        ("3", None),
        (None, None),
        (None, None),
        (None, "null"),
    ]


def test_nested_calls_grow_linearly():
    session = DuckDBSession(SessionConfig("x"))
    sizes, expr = [], "j"
    for _ in range(5):
        expr = f"get_json_object({expr}, '$[0]')"
        sizes.append(len(session._sql(f"SELECT {expr} FROM t", "spark")))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) - min(steps) <= 8, sizes
