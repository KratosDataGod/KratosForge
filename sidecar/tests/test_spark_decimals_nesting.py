"""WR-146 follow-up: the decimal and whole-number rewrite isn't tried on more operations inside one another
than it can write (MAX_NESTED_TARGETS), where it used to spend seconds before failing; and only a call to
round or bround, not a name holding "round", sends a frame of whole numbers through it."""

import gc
import logging
import time

import duckdb
import pytest
from sqlglot import parse_one

from fabric_desktop import spark_decimals
from fabric_desktop.spark_decimals import MAX_NESTED_TARGETS, spark_decimal_columns, spark_decimal_types


def _chain(n: int, term: str = "x") -> str:
    return "ROUND(" + " + ".join([term] * n) + ", 2)"


def took(call) -> float:
    """The least thread CPU time of 3 calls, with what the worker already holds left out of garbage collection
    (WR-659). Late in a long pytest worker a full collection walks every object the earlier tests left, and a
    Windows run took 1.59 s here, where the call takes about 0.01 s: the collection, not the call."""
    gc.collect()
    gc.freeze()
    try:
        best = float("inf")
        for _ in range(3):
            started = time.thread_time()
            call()
            best = min(best, time.thread_time() - started)
        return best
    finally:
        gc.unfreeze()


def test_a_long_whole_number_chain_under_round_is_left_as_it_is_at_once(caplog):
    caplog.set_level(logging.INFO, logger=spark_decimals.__name__)
    spark_decimal_columns([_chain(3)], [("x", "INT")])  # first-call imports and caches stay out of the bound
    assert spark_decimal_columns([_chain(500)], [("x", "INT")]) == [None]
    assert took(lambda: spark_decimal_columns([_chain(500)], [("x", "INT")])) < 1  # was about 23 s
    assert f"more than {MAX_NESTED_TARGETS} operations inside one another" in caplog.text


def test_a_chain_at_the_limit_is_still_given_javas_wrap_around():
    out = spark_decimal_columns([_chain(MAX_NESTED_TARGETS)], [("x", "INT")])  # n - 1 additions and the round
    assert out[0] is not None and "4294967295" in out[0][0]
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT 2147483647 AS x")
    got = con.execute(f"SELECT {out[0][0]} FROM t").fetchone()[0]
    assert got == 2147483647 * MAX_NESTED_TARGETS - 2**32 * ((2147483647 * MAX_NESTED_TARGETS + 2**31) // 2**32)


def test_the_sql_path_leaves_a_long_chain_as_it_is_too():
    con = duckdb.connect()
    con.execute("CREATE TABLE t (x INTEGER)")
    statement = parse_one(f"SELECT {_chain(200)} AS r FROM t", read="duckdb")
    assert spark_decimal_types(statement, con) is statement
    assert took(lambda: spark_decimal_types(statement, con)) < 1


@pytest.mark.parametrize("text", ["around + 1", "x + rounding", '"ROUND" + 1'])
def test_a_name_holding_round_doesnt_send_a_whole_number_frame_through_the_rewrite(text):
    columns = [("around", "INTEGER"), ("x", "INTEGER"), ("rounding", "INTEGER"), ("ROUND", "INTEGER")]
    assert spark_decimal_columns([text], columns) == [None]


@pytest.mark.parametrize("text", ["round(x, 1)", "BROUND (x + 1, 0)", "Round(x)"])
def test_a_call_to_round_still_does(text, monkeypatch):
    seen = []
    monkeypatch.setattr(spark_decimals, "_targets", lambda statement: seen.append(statement) or [])
    spark_decimal_columns([text], [("x", "INTEGER")])
    assert seen


def test_one_past_the_limit_is_left_as_it_is():
    # _chain(n) holds n targets (n - 1 additions and the round): MAX_NESTED_TARGETS is the last count rewritten
    assert spark_decimal_columns([_chain(MAX_NESTED_TARGETS + 1)], [("x", "INT")]) == [None]
