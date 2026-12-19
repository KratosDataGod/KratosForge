"""WR-991: Databricks SQL types a shift of an int as an int, as Spark does (and Spark SQL here already did). It
was a bigint, so shiftrightunsigned of it shifted 64 bits: shiftrightunsigned(shiftrightunsigned(mn, 32), 31) of
INT -2147483648 was 8589934591, where Spark gives 1. Answers are PySpark 3.5.5's."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    yield session
    session.close()


def _run(session, code, dialect):
    result = session.execute(CellRequest(f"SELECT {code} AS a FROM (SELECT CAST(-2147483648 AS INT) AS mn)",
                                         "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output
    return output["rows"][0][0]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("code, want", [
    ("shiftrightunsigned(shiftrightunsigned(mn, 32), 31)", 1),
    ("shiftrightunsigned(mn, 32)", -2147483648),
    ("typeof(shiftrightunsigned(mn, 32))", "int"),
    ("typeof(shiftrightunsigned(mn, 1))", "int"),
    ("shiftrightunsigned(mn, 1)", 1073741824),
    ("shiftright(shiftright(mn, 32), 1)", -1073741824),
    ("shiftleft(shiftleft(1, 31), 1)", 0),
    ("shiftrightunsigned(shiftrightunsigned(CAST(-1 AS BIGINT), 1), 1)", 4611686018427387903),
    ("typeof(shiftrightunsigned(CAST(-1 AS BIGINT), 1))", "bigint"),
    ("shiftrightunsigned(CAST(-1 AS TINYINT), 1)", 2147483647),
])
def test_shift_of_an_int_is_an_int(session, code, want, dialect):
    assert _run(session, code, dialect) == want
