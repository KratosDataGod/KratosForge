"""json_array_length and json_object_keys as Spark 3.5.3 answers them (WR-1307).

Spark gives NULL for text that isn't a JSON array (json_array_length) or object (json_object_keys), and NULL for a
row whose text isn't JSON at all. This PC gave 0 and [] for other JSON, and one malformed row stopped the whole
query with "Malformed JSON"."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig
from fabric_desktop.notebook import Kernel

ROWS = (
    "FROM VALUES (1, '[1]'), (2, '{\"a\":'), (3, '{\"b\":2}'), (4, NULL) AS v(id, js)"
)


@pytest.fixture(scope="module")
def spark():
    return Kernel().namespace["spark"]


@pytest.mark.parametrize(
    ("text", "length", "keys"),
    [
        ('{"a":1}', None, ["a"]),
        ('"str"', None, None),
        ("123", None, None),
        ("null", None, None),
        ("[]", 0, None),
        ("[1,[2,3]]", 2, None),
        (" [ ] ", 0, None),
        ('{"x":1,"y":{"z":2}}', None, ["x", "y"]),
        ("{}", None, []),
        ("[1,", None, None),
    ],
)
def test_length_and_keys_answer_as_spark(spark, text, length, keys):
    quoted = text.replace("'", "''")
    row = spark.sql(
        f"SELECT json_array_length('{quoted}') AS n, json_object_keys('{quoted}') AS k"
    ).collect()[0]
    assert (row.n, row.k) == (length, keys)


def test_a_malformed_row_is_null_and_the_rest_answer(spark):
    df = spark.sql(
        f"SELECT id, json_array_length(js) AS n, json_object_keys(js) AS k {ROWS}"
    )
    assert df.dtypes == [("id", "int"), ("n", "int"), ("k", "array<string>")]
    assert [tuple(r) for r in df.collect()] == [
        (1, 1, None),
        (2, None, None),
        (3, None, ["b"]),
        (4, None, None),
    ]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
def test_a_malformed_row_answers_in_a_sql_cell(dialect):
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    result = session.execute(
        CellRequest(
            f"SELECT id, json_array_length(js), json_object_keys(js) {ROWS}",
            "sql",
            dialect,
        )
    )
    assert result.status == "ok", result.outputs
    rows = [
        list(r) for r in result.outputs[-1]["rows"]
    ]  # a preview writes an array as its text
    assert [r[:2] for r in rows] == [[1, 1], [2, None], [3, None], [4, None]]
    assert [r[2] for r in rows] == [None, None, "['b']", None]
