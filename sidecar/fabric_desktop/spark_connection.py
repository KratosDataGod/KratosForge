"""The notebook Spark session's DuckDB connection (``spark.conn``) on DuckDB 2.0, where a query run with
``execute`` keeps the connection busy until its result is read to the end (WR-932).

Reading one row of ``spark.conn.execute("SELECT ...")`` in a cell left the rest of that result on the session's
connection, and every later ``show()``, ``collect()`` or ``display()`` stopped with "connection has an unfinished
result from execute()" until the kernel was restarted. On DuckDB 1.x the next statement simply ended the old
result, and Fabric's Spark keeps no such state. So the session drops such a result (``abort()``, at once, as 1.x
did; a statement in it has already run to its end) before it runs anything of its own on the connection: a call
on ``spark.conn`` other than reading the result, or a DataFrame's relation. Cancel (``interrupt``), the running
cell's progress line (``query_progress``) and ``close`` go straight to the connection.
"""

from __future__ import annotations

from typing import Any

import duckdb

# Reading the result of execute(): these leave it as it is, so execute(...) then fetchall() still reads it
_READS = frozenset({"fetchone", "fetchmany", "fetchall", "fetchdf", "fetch_df", "fetch_df_chunk", "df", "fetchnumpy",
                    "fetch_arrow_table", "fetch_record_batch", "arrow", "pl", "torch", "tf", "to_arrow_table",
                    "to_arrow_reader", "description", "rowcount"})
# Called while a cell's query runs (Cancel, the progress line, from another thread) or to end the connection:
# never wait for or drop the result first
_DIRECT = frozenset({"interrupt", "query_progress", "close"})


class SessionConnection:
    """``spark.conn``: the session's DuckDB connection, which ends a result that ``execute`` left part read before
    the connection runs anything else (module docstring)."""

    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self.connection = connection   # the DuckDB connection itself, for a function that needs its own type
        self._open = False

    def settle(self) -> None:
        """Drop the rest of a result that ``execute`` left part read, so the connection takes a new query. Its
        statement has already run to its end (an INSERT ... RETURNING has written every row); only unread rows of
        a query are dropped, at once, where ``complete()`` would run the whole query first."""
        if self._open:
            self._open = False
            self.connection.abort()  # type: ignore[attr-defined]  # DuckDB 2.0 only; the 1.x stubs have none

    def execute(self, *args: Any, **kwargs: Any) -> SessionConnection:
        self.settle()
        self.connection.execute(*args, **kwargs)
        self._open = True
        return self   # so a fetch chained on execute(...) reads through here

    def executemany(self, *args: Any, **kwargs: Any) -> SessionConnection:
        self.settle()
        self.connection.executemany(*args, **kwargs)
        self._open = True
        return self

    def __getattr__(self, name: str) -> Any:
        if name not in _READS and name not in _DIRECT:
            self.settle()
        return getattr(self.connection, name)

    def __enter__(self) -> SessionConnection:
        return self

    def __exit__(self, *exc: object) -> None:
        self.connection.__exit__(*exc)

    def __repr__(self) -> str:
        return repr(self.connection)


def settle(session: Any) -> None:
    """End a part-read result on ``session``'s connection (SessionConnection.settle), if it keeps one."""
    settle_ = getattr(getattr(session, "conn", None), "settle", None)
    if settle_ is not None:
        settle_()


def install_settled_relations(data_frame: type) -> None:
    """A DataFrame's relation, read for anything it does, first ends a part-read result on its session's
    connection: a DataFrame made before ``spark.conn.execute(...)`` ran on the same connection."""
    if isinstance(vars(data_frame).get("relation"), property):
        return

    def get(self: Any) -> Any:
        settle(self.__dict__.get("session"))
        try:
            return self.__dict__["_fd_relation"]
        except KeyError:
            raise AttributeError("relation") from None

    def put(self: Any, relation: Any) -> None:
        self.__dict__["_fd_relation"] = relation

    data_frame.relation = property(get, put)  # type: ignore[attr-defined]
