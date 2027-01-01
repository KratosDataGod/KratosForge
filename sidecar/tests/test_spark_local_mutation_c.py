"""Mutation batch 852 (docs/quality/mutation/batch-852.md), aimed at #3977 (WR-932) in spark_local.py: the notebook
Spark session wraps its connection (spark_connection.SessionConnection) on DuckDB 2.0 and later, and leaves
DuckDB's own connection on 1.x. The DuckDB version is faked, so the tests read the same on DuckDB 1.x and 2.x."""

from __future__ import annotations

import pytest

from fabric_desktop import spark_connection, spark_local


@pytest.mark.parametrize("major, wrapped", [(1, False), (2, True), (3, True)])
def test_the_connection_is_wrapped_from_duckdb_2_on(monkeypatch, major, wrapped):
    made, installed = [], []

    class Wrapper(spark_connection.SessionConnection):
        def __init__(self, connection) -> None:
            super().__init__(connection)
            made.append(self)

        def settle(self) -> None:  # DuckDB 1.x has no abort(); nothing is left part read here anyway
            self._open = False

    monkeypatch.setattr(spark_local, "duckdb_major", lambda: major)
    monkeypatch.setattr(spark_connection, "SessionConnection", Wrapper)
    monkeypatch.setattr(spark_connection, "install_settled_relations", installed.append)
    session = spark_local.LocalSparkSession()
    try:
        assert (session.conn in made) is wrapped
        assert installed == ([spark_local.DataFrame] if wrapped else [])
        assert session.conn.execute("SELECT 41 + 1").fetchall() == [(42,)]
    finally:
        session.conn.close()
