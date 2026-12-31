"""WR-932: a query run with spark.conn.execute() and read part way no longer blocks the notebook's Spark session.

On DuckDB 2.0 its unread rows kept the connection busy, so every later show(), collect() or display() stopped
with "connection has an unfinished result from execute()" until the kernel was restarted. DuckDB 1.x (and
Fabric's Spark) have no such state: the next statement ends the old result.
"""

from __future__ import annotations

import contextlib
import io
import time

import duckdb
import pytest

from fabric_desktop import spark_local
from fabric_desktop.duckdb_rows import duckdb_major
from fabric_desktop.notebook import Kernel
from tests.cpu_time import gc_paused


@pytest.fixture()
def spark():
    return Kernel().namespace["spark"]


def _part_read(spark) -> None:
    assert spark.conn.execute("SELECT * FROM range(100000)").fetchone() == (0,)


def test_spark_work_after_a_part_read_result(spark):
    _part_read(spark)
    assert spark.range(3).count() == 3
    _part_read(spark)
    assert spark.sql("SELECT 1 AS a").collect()[0]["a"] == 1
    _part_read(spark)
    assert list(spark.createDataFrame([(1,), (2,)], ["a"]).toPandas()["a"]) == [1, 2]
    _part_read(spark)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        spark.sql("SELECT 'x' AS s").show()
    assert "|  x|" in out.getvalue()
    _part_read(spark)
    spark.conf.set("spark.sql.session.timeZone", "UTC")
    assert spark.conf.get("spark.sql.session.timeZone") == "UTC"


def test_a_dataframe_made_before_the_part_read_result(spark):
    df = spark.sql("SELECT * FROM range(5) t(i) WHERE i > 1")
    _part_read(spark)
    assert [r.i for r in df.orderBy("i").collect()] == [2, 3, 4]
    _part_read(spark)
    assert df.count() == 3


def test_the_result_itself_is_still_read_as_before(spark):
    con = spark.conn
    assert con.execute("SELECT * FROM range(5)").fetchone() == (0,)
    assert con.fetchone() == (1,)
    assert con.fetchmany(2) == [(2,), (3,)]
    assert con.fetchall() == [(4,)]
    assert [d[0] for d in spark.conn.execute("SELECT 1 AS a, 'b' AS b").description] == ["a", "b"]
    assert spark.conn.fetchall() == [(1, "b")]
    assert list(spark.conn.execute("SELECT 7 AS n").df()["n"]) == [7]


def test_statements_run_at_once(spark):
    spark.conn.execute("CREATE OR REPLACE TEMP TABLE kf_wr932 AS SELECT * FROM range(3) t(i)")
    spark.conn.execute("INSERT INTO kf_wr932 VALUES (?)", [9])
    spark.conn.executemany("INSERT INTO kf_wr932 VALUES (?)", [[10], [11]])
    assert spark.sql("SELECT sum(i) AS s FROM kf_wr932").collect()[0]["s"] == 0 + 1 + 2 + 9 + 10 + 11
    spark.conn.execute("DROP TABLE kf_wr932")


@pytest.mark.skipif(duckdb_major() < 2, reason="DuckDB 1.x keeps no part-read result: spark.conn is DuckDB's own")
def test_the_connection_itself_is_at_hand(spark):
    assert isinstance(spark.conn.connection, duckdb.DuckDBPyConnection)
    assert duckdb.sql("SELECT 42", connection=spark.conn.connection).fetchall() == [(42,)]


_BIG = "SELECT range, md5(range::VARCHAR) FROM range(50000000)"  # seconds of work when run to its end


def test_the_next_query_after_a_part_read_result_is_quick(spark):
    # the rest of a peeked result is dropped, not run (complete() took the whole query's time first)
    spark.conn.execute(_BIG).fetchone()
    with gc_paused():
        started = time.thread_time()
        assert spark.conn.execute("SELECT 1").fetchall() == [(1,)]
        spark.conn.execute(_BIG).fetchone()
        assert spark.range(2).count() == 2
        assert time.thread_time() - started < 1.0


def test_cancel_with_an_unread_result_is_quick(spark):
    # Cancel (spark_local.interrupt) goes straight to the connection: it doesn't run the open result first
    spark.conn.execute(_BIG)
    with gc_paused():
        started = time.thread_time()
        spark_local.interrupt()
        spark.conn.query_progress()
        assert time.thread_time() - started < 1.0
    spark.conn.execute("SELECT 1").fetchall()  # the interrupt is used up by the dropped result or this
    assert spark.range(2).count() == 2


def test_cancel_progress_and_close_never_touch_the_open_result(monkeypatch):
    from fabric_desktop.spark_connection import SessionConnection
    con = SessionConnection(duckdb.connect())
    con.execute("SELECT * FROM range(5)").fetchone()
    monkeypatch.setattr(con, "settle", lambda: pytest.fail("settled"))
    con.query_progress()
    con.interrupt()
    con.close()


def test_cancel_stops_a_cell_reading_a_spark_conn_result(spark):
    # Cancel runs on another thread while the cell reads: it must reach the query, not wait on or drop the result
    import threading
    reading, outcome = threading.Event(), []

    def cell() -> None:
        try:
            result = spark.conn.execute("SELECT range % 13 AS x FROM range(2000000000)")
            while result.fetchmany(100000):
                reading.set()
            outcome.append("read to the end")
        except duckdb.InterruptException:
            outcome.append("cancelled")
        except duckdb.InvalidInputException as exc:  # DuckDB 1.x, interrupted between two fetchmany calls
            outcome.append("cancelled" if "INTERRUPT Error" in str(exc) else repr(exc))
        except Exception as exc:  # noqa: BLE001 - the test says what happened instead
            outcome.append(repr(exc))
        finally:
            reading.set()

    thread = threading.Thread(target=cell, daemon=True)
    thread.start()
    assert reading.wait(60)
    spark_local.interrupt()
    thread.join(60)
    assert not thread.is_alive() and outcome == ["cancelled"]
    spark.conn.execute("SELECT 1").fetchall()
    assert spark.range(2).count() == 2
