"""spark_decimals.py at the lines #4045 (WR-988, WR-989) and #4060 (WR-938) changed
(docs/quality/mutation/batch-866.md).

_float_kind reads a rewrite's own type only when it is a DOUBLE or FLOAT; any other node is "not a double". ceil
and floor of a whole number to some places ask it about their operand; their decimal types are pinned as
the module gives them today (a DOUBLE when the decimal pass gives up)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("mutation-866-decimals"))
    yield session
    session.close()


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize("query, want", [
    ("SELECT ceil(5, 1), typeof(ceil(5, 1))", (Decimal("5"), "decimal(11,0)")),
    ("SELECT floor(c, -1), typeof(floor(c, -1)) FROM VALUES (CAST(15 AS BIGINT)) t(c)", (Decimal("10"), "decimal(21,0)")),
])
def test_ceil_and_floor_of_a_whole_number_to_places_are_decimals(session, dialect, query, want):
    assert session._con.sql(session._sql(query, dialect)).fetchall()[0] == want
