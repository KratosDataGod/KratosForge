"""A DOUBLE past FLOAT's range cast to FLOAT is Infinity, as Spark casts it (WR-194).

Spark's cast of a double to a float is Java's d2f, with ANSI on or off: it doesn't check the range, so
CAST(1e300D AS FLOAT) is Infinity. Here DuckDB's CAST stopped on it (Databricks SQL) and its TRY_CAST gave NULL
(Spark SQL). Expected values are worked out from Spark's rule, not run on Spark: UNVERIFIED there.
"""

from __future__ import annotations

import math

import pytest

from fabric_desktop.engines import local_sql as ls
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    s = ls.DuckDBAdapter().open_session(SessionConfig("nb"))
    yield s
    s.close()


def rows(session, query: str, dialect: str) -> list:
    result = session.execute(CellRequest(query, "sql", dialect=dialect))
    assert result.status == "ok", result.outputs
    return result.outputs[-1]["rows"]


DIALECTS = pytest.mark.parametrize("dialect", ["databricks", "spark"])


def number(value):
    return float(value) if isinstance(value, str) else value  # the rows write inf and nan as text


@DIALECTS
def test_a_literal_past_the_range_is_infinity(session, dialect):
    got = rows(session, "SELECT CAST(1e300D AS FLOAT), CAST(-1e300D AS FLOAT), try_cast(1e39D AS FLOAT)", dialect)
    assert [number(v) for v in got[0]] == [math.inf, -math.inf, math.inf]


@DIALECTS
def test_a_column_past_the_range_is_infinity_and_others_keep_their_value(session, dialect):
    query = "SELECT CAST(x AS FLOAT) FROM VALUES (1e300D), (-1e300D), (1.5D), (3.4028235e38D), (NULL) AS t(x)"
    assert [number(r[0]) for r in rows(session, query, dialect)] == [
        math.inf, -math.inf, 1.5, 3.4028234663852886e38, None]


@DIALECTS
def test_nan_text_whole_numbers_and_decimals_keep_their_casts(session, dialect):
    got = rows(session, "SELECT CAST(CAST('NaN' AS DOUBLE) AS FLOAT), CAST('1.5' AS FLOAT), CAST(2 AS FLOAT), "
                        "CAST(1.25BD AS FLOAT)", dialect)[0]
    assert math.isnan(number(got[0])) and got[1:] == [1.5, 2.0, 1.25]


def test_a_timestamp_still_gives_its_seconds(session):
    got = rows(session, "SELECT CAST(TIMESTAMP'1970-01-01 00:00:01.5 UTC' AS FLOAT)", "spark")
    assert got == [[1.5]]
