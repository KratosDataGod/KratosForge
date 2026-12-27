"""Mutation testing batch 807: spark_branch_types (WR-933) on Databricks SQL, for least() over numbers.

The answer follows Spark's type rule (findWiderTypeForTwo), as WR-933's own tests do."""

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

