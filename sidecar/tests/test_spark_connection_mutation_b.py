"""Mutation batch 852 (docs/quality/mutation/batch-852.md), aimed at #3977 (WR-932): spark_connection.py, the
notebook Spark session's connection, which drops a result that ``execute`` left part read before it runs anything
else. A stand-in connection records what the wrapper asks of it, so the tests read the same on DuckDB 1.x and 2.x."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from fabric_desktop import spark_connection
from fabric_desktop.spark_connection import SessionConnection


class Recorded:
    """A connection that records each call; ``abort`` is what drops a part-read result."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def execute(self, *_args, **_kwargs):
        self.calls.append("execute")

    def executemany(self, *_args, **_kwargs):
        self.calls.append("executemany")

    def abort(self) -> None:
        self.calls.append("abort")

    def sql(self, *_args, **_kwargs):
        self.calls.append("sql")

    def fetchall(self):
        self.calls.append("fetchall")
        return []

    def __exit__(self, *_exc) -> None:
        self.calls.append("exit")

    def __repr__(self) -> str:
        return "<the connection>"


def test_nothing_is_dropped_before_the_first_result():
    raw = Recorded()
    con = SessionConnection(raw)
    con.execute("SELECT 1")
    con.sql("SELECT 2")
    assert raw.calls == ["execute", "abort", "sql"]


def test_a_second_execute_drops_the_first_ones_result():
    raw = Recorded()
    con = SessionConnection(raw)
    con.execute("SELECT 1")
    con.execute("SELECT 2")
    assert raw.calls == ["execute", "abort", "execute"]


def test_an_execute_result_is_dropped_once_before_the_next_call():
    raw = Recorded()
    con = SessionConnection(raw)
    assert con.execute("SELECT 1") is con
    con.fetchall()  # reading the result leaves it as it is
    con.sql("SELECT 2")
    con.sql("SELECT 3")  # dropped already: no second abort
    assert raw.calls == ["execute", "fetchall", "abort", "sql", "sql"]


def test_an_executemany_result_is_dropped_too_and_reads_through_the_wrapper():
    raw = Recorded()
    con = SessionConnection(raw)
    assert con.executemany("INSERT INTO t VALUES (?)", [[1], [2]]) is con
    con.sql("SELECT 2")
    assert raw.calls == ["executemany", "abort", "sql"]


def test_with_block_and_repr_are_the_connections():
    raw = Recorded()
    con = SessionConnection(raw)
    with con as inside:
        assert inside is con
    assert raw.calls == ["exit"]
    assert repr(con) == "<the connection>"


def test_settle_of_a_session_with_and_without_a_wrapper():
    raw = Recorded()
    con = SessionConnection(raw)
    con.execute("SELECT 1")
    spark_connection.settle(SimpleNamespace(conn=con))
    assert raw.calls == ["execute", "abort"]
    spark_connection.settle(SimpleNamespace(conn=object()))  # DuckDB's own connection: nothing to settle
    spark_connection.settle(None)


def _frame_class() -> type:
    class Frame:
        def __init__(self, session, relation) -> None:
            self.session = session
            self.relation = relation
    return Frame


def test_installed_relation_settles_the_session_and_reads_back():
    Frame = _frame_class()
    spark_connection.install_settled_relations(Frame)
    installed = vars(Frame)["relation"]
    assert isinstance(installed, property)
    spark_connection.install_settled_relations(Frame)  # a second install leaves the first
    assert vars(Frame)["relation"] is installed
    raw = Recorded()
    con = SessionConnection(raw)
    relation = object()
    frame = Frame(SimpleNamespace(conn=con), relation)
    con.execute("SELECT 1")
    assert frame.relation is relation
    assert raw.calls == ["execute", "abort"]


def test_a_relation_never_set_is_an_attribute_error():
    Frame = _frame_class()
    spark_connection.install_settled_relations(Frame)
    frame = Frame.__new__(Frame)
    with pytest.raises(AttributeError, match="relation"):
        frame.relation  # noqa: B018 - the read is the test
    assert getattr(frame, "relation", "none") == "none"
