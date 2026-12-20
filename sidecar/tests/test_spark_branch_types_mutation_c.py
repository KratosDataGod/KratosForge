"""Mutation testing batch 807: spark_branch_types (WR-933) on Databricks SQL, for least() over numbers and a
set operation inside another one.

Answers follow Spark's type rules (findWiderTypeForTwo, WidenSetOperationTypes), as WR-933's own tests do."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    result = session.execute(CellRequest(
        "CREATE TABLE t (i INT, l BIGINT, d DECIMAL(4,1)); INSERT INTO t VALUES (1, 2, 1.5)", "sql", "databricks"))
    assert result.status == "ok"
    yield session
    session.close()


def _rows(session, sql):
    result = session.execute(CellRequest(sql, "sql", "databricks"))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output.get("evalue")
    return output["rows"]


def test_least_of_numbers_takes_the_wider_decimal(session):
    # INT and BIGINT give BIGINT, a DECIMAL(20,0); with DECIMAL(4,1) that is DECIMAL(21,1). Only text among
    # other types keeps greatest and least from widening.
    assert _rows(session, "SELECT typeof(least(i, l, d)), least(i, l, d) FROM t") == [["decimal(21,1)", "1.0"]]


def test_an_inner_set_operation_is_widened_before_the_outer_one(session):
    # the inner UNION makes the DATE a TIMESTAMP, so as text it is written with its time
    rows = _rows(session, "SELECT c FROM ((SELECT DATE'2024-01-01' AS c UNION ALL "
                          "SELECT TIMESTAMP'2024-01-02 03:00:00') UNION ALL SELECT 'x') ORDER BY 1")
    # its time is the point here; how the zone is written is WR-1066's (DuckDB 2.0.1 writes +00 today)
    assert rows[0][0].startswith("2024-01-01 00:00:00")
    assert rows[-1] == ["x"]
