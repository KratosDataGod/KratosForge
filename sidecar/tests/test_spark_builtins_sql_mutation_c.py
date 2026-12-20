"""spark_builtins_sql.py at the lines #4060 (WR-938) changed (docs/quality/mutation/batch-866.md).

Only a rewrite of a function Spark answers as a DOUBLE (rint, sqrt, expm1, hypot and the like) is typed DOUBLE. A
rewrite of a whole-number function (crc32, positive, factorial) keeps its own type, so an array, map or struct
of one cast to text writes it as a whole number, as Spark does, not as 3.904355907E9."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("mutation-866-builtins"))
    yield session
    session.close()


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("query, want", [
    ("SELECT CAST(array(crc32('a')) AS STRING)", "[3904355907]"),
    ("SELECT CAST(map('k', positive(5)) AS STRING)", "{k -> 5}"),
    ("SELECT CAST(named_struct('a', upper('ab'), 'b', factorial(5)) AS STRING)", "{AB, 120}"),
    ("SELECT CAST(named_struct('a', expm1(0D)) AS STRING)", "{0.0}"),
])
def test_only_a_double_functions_rewrite_is_typed_double(session, dialect, query, want):
    assert session._con.sql(session._sql(query, dialect)).fetchall()[0][0] == want
