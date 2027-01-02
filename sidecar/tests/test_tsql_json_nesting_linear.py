"""WR-1334: JSON_VALUE and JSON_QUERY read their document once, so nested calls grow the translated SQL linearly.

Each rewrite names the document three to five times (its type, its text, its length and, in strict mode, whether it
is NULL). Before WR-1334 a call nested in the document was copied into each of those places, so four levels of
JSON_VALUE came to about 7,800 characters and each level multiplied the size again. The document is now bound once
(the same binding the decimal rewrites use), and the answers are the same.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata.tsql import translate

_COLUMNS = {"dbo": {"docs": {"id": "INT", "j": "VARCHAR(8000)"}}}


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("jsonnest") / "app" / "local-data")
    e = local.engine(local.create("JsonNest")["id"])
    e.execute("CREATE TABLE dbo.docs (id INT, j VARCHAR(8000))", dialect="tsql")
    e.execute("""INSERT INTO dbo.docs VALUES (1, '{"a":"{\\"a\\":\\"{\\\\\\"a\\\\\\":\\\\\\"x\\\\\\"}\\"}"}'), """
              """(2, '{"a":{"a":{"a":[1]}}}'), (3, NULL)""", dialect="tsql")
    yield e
    local.close_all()


def _nested(function: str, inner: str, depth: int, path: str = "$.a") -> str:
    for _ in range(depth):
        inner = f"{function}({inner}, '{path}')"
    return inner


def _steps(sizes: list[int]) -> list[int]:
    return [b - a for a, b in zip(sizes, sizes[1:], strict=False)]


@pytest.mark.parametrize("function", ["JSON_VALUE", "JSON_QUERY"])
@pytest.mark.parametrize("path", ["$.a", "strict $.a"])
@pytest.mark.parametrize("where", ["SELECT {e} FROM dbo.docs", "SELECT id FROM dbo.docs WHERE {e} IS NOT NULL",
                                   "SELECT MAX(id) FROM dbo.docs GROUP BY j HAVING MAX({e}) IS NOT NULL"],
                         ids=["select", "where", "having"])
def test_nested_calls_grow_linearly(function, path, where):
    sizes = [len(translate(where.format(e=_nested(function, "j", depth, path)), _COLUMNS)[0][0])
             for depth in range(1, 11)]
    assert sizes[-1] < 30_000, sizes
    steps = _steps(sizes[1:])
    assert max(steps) <= 2 * min(steps), sizes


def test_nested_json_value_reads_each_level(engine):
    # row 1 holds JSON text inside JSON text: each JSON_VALUE unwraps one level
    rows = engine.execute(f"SELECT id, {_nested('JSON_VALUE', 'j', 3)} FROM dbo.docs ORDER BY id",
                          dialect="tsql")["rows"]
    assert rows == [[1, "x"], [2, None], [3, None]]


def test_nested_json_query_reads_each_level(engine):
    rows = engine.execute(f"SELECT id, {_nested('JSON_QUERY', 'j', 3)} FROM dbo.docs ORDER BY id",
                          dialect="tsql")["rows"]
    assert [r[0] for r in rows] == [1, 2, 3] and rows[0][1] is None and rows[2][1] is None
    assert rows[1][1].replace(" ", "") == "[1]"


def test_nested_calls_run_under_having(engine):
    sql = (f"SELECT MAX(id) FROM dbo.docs GROUP BY j HAVING MAX({_nested('JSON_VALUE', 'j', 3)}) = 'x'")
    assert engine.execute(sql, dialect="tsql")["rows"] == [[1]]


def test_strict_mode_still_stops_on_a_missing_property_when_nested(engine):
    with pytest.raises(Exception, match="doesn't exist"):
        engine.execute(f"SELECT {_nested('JSON_VALUE', 'j', 2, 'strict $.zz')} FROM dbo.docs WHERE id = 2",
                       dialect="tsql")
