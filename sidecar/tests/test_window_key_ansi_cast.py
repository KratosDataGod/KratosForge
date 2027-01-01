"""DuckDB 2.0 binds no volatile window key, and the ERROR() of an ANSI cast is volatile, so a Databricks cell with
rank() OVER (ORDER BY CAST(x AS INT)) failed to bind there ("ORDER BY window expressions cannot be volatile") while
DuckDB 1.5 ran it. On DuckDB 2 the key now keeps its value, and a malformed value still stops the query as Spark does when it
sorts, whatever LIMIT or QUALIFY keeps."""

from __future__ import annotations

import time

import duckdb
import pytest
import sqlglot

from fabric_desktop import databricks_coverage, sql
from fabric_desktop.engines.local_sql import _databricks
from tests.cpu_time import gc_paused

T = "FROM VALUES ('1'), ('2'), ('2') AS t(x)"
BAD = "FROM VALUES ('1'), ('a') AS t(x)"


def rows(code: str) -> list:
    return databricks_coverage.run(code, databricks_coverage.connect())


@pytest.mark.parametrize(("code", "want"), [
    (f"SELECT rank() OVER (ORDER BY CAST(x AS INT)) {T}", [[1], [2], [2]]),
    (f"SELECT rank() OVER (ORDER BY CAST(x AS INT) DESC) {T}", [[1], [1], [3]]),
    (f"SELECT x, count(*) OVER (PARTITION BY CAST(x AS INT)) {T}", [["1", 1], ["2", 2], ["2", 2]]),
    (f"SELECT x, rank() OVER (PARTITION BY CAST(x AS BIGINT) ORDER BY CAST(x AS INT)) {T}",
     [["1", 1], ["2", 1], ["2", 1]]),
    (f"SELECT sum(CAST(x AS INT)) OVER (ORDER BY CAST(x AS DECIMAL(5, 1))) {T}", [[1], [5], [5]]),
    (f"SELECT x {T} QUALIFY rank() OVER (ORDER BY CAST(x AS INT)) = 1", [["1"]]),
    (f"SELECT first_value(x) IGNORE NULLS OVER (ORDER BY CAST(x AS INT) DESC) {T}", [["2"], ["2"], ["2"]]),
    # a FILTER over a window is refused as in Spark (WR-1050); the CASE that Spark takes instead binds the same way
    (f"SELECT count(CASE WHEN x = '2' THEN x END) OVER (ORDER BY CAST(x AS INT)) {T}", [[0], [2], [2]]),
    (f"SELECT x {T} ORDER BY rank() OVER (ORDER BY CAST(x AS INT)) DESC LIMIT 1", [["2"]]),
    (f"SELECT x, row_number() OVER (ORDER BY CAST(x AS INT), x) {T} ORDER BY 2 LIMIT 1", [["1", 1]]),
])
def test_a_cast_window_key_binds(code, want):
    assert rows(code) == want


@pytest.mark.parametrize("code", [
    f"SELECT rank() OVER (ORDER BY CAST(x AS INT)) {BAD}",
    f"SELECT count(*) OVER (PARTITION BY CAST(x AS INT)) {BAD}",
    f"SELECT x, rank() OVER (ORDER BY CAST(x AS INT)) {BAD} ORDER BY x LIMIT 1",
    f"SELECT x {BAD} QUALIFY x = '1' AND rank() OVER (ORDER BY CAST(x AS INT)) > 0",
    # the malformed row would sort last: the count reads every row, not only those before it
    "SELECT x, rank() OVER (ORDER BY CAST(x AS INT)) FROM VALUES ('1'), ('2'), ('9a') AS t(x) ORDER BY x LIMIT 1",
    # in a partition whose rows QUALIFY drops afterwards
    ("SELECT p, x FROM VALUES ('a', '1'), ('b', 'x') AS t(p, x) "
     "QUALIFY x = '1' AND rank() OVER (PARTITION BY p ORDER BY CAST(x AS INT)) = 1"),
    f"SELECT first_value(x) IGNORE NULLS OVER (ORDER BY CAST(x AS INT)) {BAD}",
    f"SELECT count(CASE WHEN x = '1' THEN x END) OVER (PARTITION BY CAST(x AS INT)) {BAD}",
    # only the second of two keys is malformed
    "SELECT rank() OVER (ORDER BY CAST(y AS INT), CAST(x AS INT)) FROM VALUES ('1', '1'), ('a', '2') AS t(x, y)",
    # inside a subquery and a CTE
    f"SELECT x FROM (SELECT x, rank() OVER (ORDER BY CAST(x AS INT)) r {BAD}) WHERE x = '1'",
    f"WITH c AS (SELECT x, rank() OVER (ORDER BY CAST(x AS INT)) r {BAD}) SELECT x FROM c WHERE x = '1' LIMIT 1",
])
def test_a_malformed_key_still_stops(code):
    with pytest.raises(duckdb.Error, match=r"\[CAST_INVALID_INPUT\] The value '(a|x|9a)'"):
        rows(code)


def test_a_try_cast_key_and_a_query_without_error_are_left_as_written():
    statement = sqlglot.parse_one("SELECT rank() OVER (ORDER BY TRY_CAST(x AS INT)) FROM t", read="duckdb")
    assert sql._window_keys_without_error(statement) is statement
    stopping = sqlglot.parse_one("SELECT ERROR('e'), rank() OVER (ORDER BY x) FROM t", read="duckdb")
    assert sql._window_keys_without_error(stopping) is stopping


def test_only_the_key_s_error_turns_to_null(monkeypatch):
    monkeypatch.setattr(sql, "duckdb_major", lambda: 2)
    statement = sqlglot.parse_one(
        "SELECT sum(CASE WHEN y THEN ERROR('a') END) OVER (PARTITION BY p ORDER BY CASE WHEN x THEN ERROR('b') END) "
        "FROM t", read="duckdb")
    written = sql.duckdb_sql(statement)
    assert written.count("ERROR('a')") == 1 and written.count("ERROR('b')") == 1  # once, in the count
    assert "COUNT(HASH(CASE WHEN x THEN ERROR('b') END)) OVER (PARTITION BY p) < 0" in written
    assert "ORDER BY CASE WHEN x THEN NULL END" in written
    assert "COUNT(" not in statement.sql("duckdb")  # the caller's statement is not changed


def test_a_filter_on_the_partition_key_runs_before_the_window():
    """Spark and DuckDB both push a filter on a window's PARTITION BY columns below it, so a partition the filter
    drops is never sorted (main ran this the same way on DuckDB 1.5)."""
    assert rows("SELECT p, x FROM VALUES ('a', '1'), ('b', 'x') AS t(p, x) "
                "QUALIFY p = 'a' AND rank() OVER (PARTITION BY p ORDER BY CAST(x AS INT)) = 1") == [["a", "1"]]


def test_many_stopping_keys_grow_the_sql_in_line():
    """Each stopping key is written twice (as the key, and in the count), and the partitions twice, not once per
    key."""
    keys = ", ".join(f"CAST(s AS INT) + {i}" for i in range(50))
    code = f"SELECT rank() OVER (PARTITION BY {keys} ORDER BY {keys}) FROM VALUES ('1') AS t(s)"
    statement = _databricks(code)[-1]
    before = len(statement.sql("duckdb"))
    with gc_paused():
        started = time.thread_time()
        written = sql._window_keys_without_error(statement).sql("duckdb")
        assert time.thread_time() - started < 10
    assert len(written) < 2.5 * before
    assert rows(code) == [[1]]


N = "WINDOW w AS (ORDER BY CAST(x AS INT))"


@pytest.mark.parametrize(("code", "want"), [
    (f"SELECT rank() OVER w {T} {N}", [[1], [2], [2]]),
    (f"SELECT rank() OVER (w) {T} {N}", [[1], [2], [2]]),
    (f"SELECT first_value(x) IGNORE NULLS OVER w, count(CASE WHEN x = '2' THEN x END) OVER w {T} {N}",
     [["1", 0], ["1", 2], ["1", 2]]),
    (f"SELECT x, sum(CAST(x AS INT)) OVER (w ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) {T} {N}",
     [["1", 1], ["2", 3], ["2", 4]]),
    (f"SELECT rank() OVER (w ORDER BY CAST(x AS INT)) {T} WINDOW w AS (PARTITION BY CAST(x AS BIGINT))",
     [[1], [1], [1]]),
    (f"SELECT x {T} QUALIFY rank() OVER w = 1 {N}", [["1"]]),
    (f"SELECT 1 {T} {N} LIMIT 1", [[1]]),  # named by nothing
    (f"SELECT rank() OVER w, x {T} WINDOW w AS (ORDER BY x)", [[1, "1"], [2, "2"], [2, "2"]]),  # nothing to fix
])
def test_a_named_window_s_cast_key_binds(code, want):
    assert rows(code) == want


@pytest.mark.parametrize("code", [
    f"SELECT rank() OVER w {BAD} {N}",
    # the malformed row would sort last
    f"SELECT x, rank() OVER w FROM VALUES ('1'), ('2'), ('9a') AS t(x) {N} ORDER BY x LIMIT 1",
    # in a partition whose rows QUALIFY drops afterwards
    ("SELECT p, x FROM VALUES ('a', '1'), ('b', 'x') AS t(p, x) QUALIFY x = '1' AND rank() OVER w = 1 "
     "WINDOW w AS (PARTITION BY p ORDER BY CAST(x AS INT))"),
    # inside a subquery and a CTE
    f"SELECT x FROM (SELECT x, rank() OVER w r {BAD} {N}) WHERE x = '1'",
    f"WITH c AS (SELECT x, rank() OVER w r {BAD} {N}) SELECT x FROM c WHERE x = '1' LIMIT 1",
])
def test_a_named_window_s_malformed_key_still_stops(code):
    with pytest.raises(duckdb.Error, match=r"\[CAST_INVALID_INPUT\] The value '(a|x|9a)'"):
        rows(code)


def test_a_named_window_is_written_out_where_it_is_named(monkeypatch):
    monkeypatch.setattr(sql, "duckdb_major", lambda: 2)
    statement = sqlglot.parse_one("SELECT rank() OVER w, lag(x) OVER v FROM t WINDOW w AS (PARTITION BY p ORDER BY "
                                  "CASE WHEN x THEN ERROR('b') END), v AS (ORDER BY y)", read="duckdb")
    written = sql.duckdb_sql(statement)
    assert "RANK() OVER (PARTITION BY p ORDER BY CASE WHEN x THEN NULL END" in written
    assert "WINDOW v AS (ORDER BY y" in written and "w AS" not in written  # the other is kept
    assert "OVER v" in written and "WINDOW w AS" in statement.sql("duckdb")  # the caller's statement is kept


def test_a_window_naming_another_is_written_out_too():
    statement = sqlglot.parse_one("SELECT rank() OVER v FROM t WINDOW w AS (ORDER BY CASE WHEN x THEN ERROR('b') END), "
                                  "v AS (w)", read="duckdb")
    written = sql._window_keys_without_error(statement).sql("duckdb")
    assert "OVER v" not in written and "WINDOW" not in written and "ORDER BY CASE WHEN x THEN NULL END" in written


@pytest.mark.parametrize(("value", "frame", "want"), [
    ("sum(CAST(x AS INT))", "ROWS BETWEEN 1 PRECEDING AND CURRENT ROW", [[1], [3], [5], [7]]),
    ("count(*)", "RANGE BETWEEN 1 PRECEDING AND CURRENT ROW", [[1], [2], [2], [2]]),
])
def test_a_named_window_s_frame_is_kept(value, frame, want):
    assert rows(f"SELECT {value} OVER w FROM VALUES ('1'), ('2'), ('3'), ('4') AS t(x) "
                f"WINDOW w AS (ORDER BY CAST(x AS INT) {frame}) ORDER BY CAST(x AS INT)") == want


@pytest.mark.parametrize("own", ["ROWS BETWEEN 2 PRECEDING AND CURRENT ROW", "ORDER BY x"])
def test_a_framed_named_window_with_more_of_its_own_is_refused(own):
    with pytest.raises(duckdb.Error):
        rows(f"SELECT count(*) OVER (w {own}) FROM VALUES ('1'), ('2') AS t(x) "
             "WINDOW w AS (PARTITION BY CAST(x AS INT) ROWS BETWEEN 1 PRECEDING AND CURRENT ROW)")


C = "FROM VALUES ('a', '1', 2), ('a', '2', 1), ('b', '3', 1) AS t(p, x, g)"
W1 = "w1 AS (PARTITION BY CAST(x AS INT) > 1)"


@pytest.mark.parametrize(("code", "want"), [
    (f"SELECT x, rank() OVER w2 {C} WINDOW {W1}, w2 AS (w1 ORDER BY g) ORDER BY x", [["1", 1], ["2", 1], ["3", 1]]),
    (f"SELECT x, rank() OVER w2 {C} WINDOW w2 AS (w1 ORDER BY g), {W1} ORDER BY x", [["1", 1], ["2", 1], ["3", 1]]),
    ((f"SELECT x, sum(g) OVER w3 {C} WINDOW {W1}, w2 AS (w1 ORDER BY g), w3 AS (w2 ROWS BETWEEN 1 "
      "PRECEDING AND CURRENT ROW) ORDER BY x"), [["1", 2], ["2", 1], ["3", 2]]),
    # count(*), not rank(): rank() over w1 (no ORDER BY) is refused, as Spark stops on it (WR-925)
    (f"SELECT x, count(*) OVER w1, rank() OVER (w2) {C} WINDOW {W1}, w2 AS (w1 ORDER BY g) ORDER BY x",
     [["1", 1, 1], ["2", 2, 1], ["3", 2, 1]]),
])
def test_a_chain_of_named_windows_binds(code, want):
    assert rows(code) == want


@pytest.mark.parametrize(("code", "want"), [
    # rank()'s own frame (ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW): any other is refused, as Spark stops
    # on it (WR-925). Listed child first, so it takes as many rounds as the chain is long
    pytest.param(f"SELECT x, rank() OVER w3 {C} WINDOW w3 AS (w2 ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), "
                 f"w2 AS (w1 ORDER BY g), {W1} ORDER BY x", [["1", 1], ["2", 1], ["3", 1]]),
    # the cast in a middle step only
    pytest.param(f"SELECT x, rank() OVER w3 {C} WINDOW w1 AS (PARTITION BY p), w2 AS (w1 ORDER BY CAST(x AS INT)), "
                 "w3 AS (w2 ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) ORDER BY x", [["1", 1], ["2", 2], ["3", 1]]),
])
def test_a_chain_resolves_whatever_its_order_and_wherever_its_cast(code, want):
    assert rows(code) == want


@pytest.mark.parametrize("clause", [f"{N}, w AS (ORDER BY x DESC)", "WINDOW w AS (ORDER BY x DESC), " + N[7:]])
def test_a_window_name_given_twice_is_refused(clause):
    with pytest.raises(duckdb.Error):
        rows(f"SELECT rank() OVER w {T} {clause}")


def test_a_chain_s_malformed_key_still_stops():
    with pytest.raises(duckdb.Error, match=r"\[CAST_INVALID_INPUT\] The value 'a'"):
        rows(f"SELECT rank() OVER w2 {BAD} WINDOW w1 AS (PARTITION BY CAST(x AS INT)), w2 AS (w1 ORDER BY x)")


def test_a_chain_sql_refuses_keeps_the_window_it_names():
    # an ORDER BY over one already ordered: DuckDB's own refusal, not a missing w1
    with pytest.raises(duckdb.Error) as raised:
        rows(f"SELECT rank() OVER w2 {T} {N.replace('w AS', 'w1 AS')}, w2 AS (w1 ORDER BY x)")
    assert "does not exist" not in str(raised.value)


# WR-170: DuckDB 1.5 lost w1's PARTITION BY where a window adds a frame to one naming it, with no cast anywhere
F = "ROWS BETWEEN 1 PRECEDING AND CURRENT ROW"
P = "FROM VALUES ('1', 2), ('2', 1), ('3', 1) AS t(x, g)"
P1 = "w1 AS (PARTITION BY x > '1')"


@pytest.mark.parametrize("code", [
    f"SELECT x, sum(g) OVER (w2 {F}) {P} WINDOW {P1}, w2 AS (w1 ORDER BY g) ORDER BY x",
    f"SELECT x, sum(g) OVER w3 {P} WINDOW {P1}, w2 AS (w1 ORDER BY g), w3 AS (w2 {F}) ORDER BY x",
    f"SELECT x, sum(g) OVER w3 {P} WINDOW w3 AS (w2 {F}), w2 AS (w1 ORDER BY g), {P1} ORDER BY x",
    f"SELECT * FROM (SELECT x, sum(g) OVER (w2 {F}) s {P} WINDOW {P1}, w2 AS (w1 ORDER BY g)) ORDER BY x",
])
def test_a_frame_over_a_chain_keeps_its_partition(code):
    assert rows(code) == [["1", 2], ["2", 1], ["3", 2]]


def test_a_frame_over_a_chain_keeps_its_stop():
    with pytest.raises(duckdb.Error, match=r"\[CAST_INVALID_INPUT\] The value 'a'"):
        rows(f"SELECT sum(1) OVER w3 {BAD} WINDOW w1 AS (PARTITION BY CAST(x AS INT)), w2 AS (w1 ORDER BY x), "
             f"w3 AS (w2 {F})")


@pytest.mark.parametrize("dialect", ["spark", "duckdb"])
def test_a_chain_is_written_out_for_duckdb_1(monkeypatch, dialect):
    monkeypatch.setattr(sql, "duckdb_major", lambda: 1)
    statement = sqlglot.parse_one("SELECT sum(g) OVER (w2 ROWS 1 PRECEDING), rank() OVER w1 FROM t "
                                  "WINDOW w1 AS (PARTITION BY p), w2 AS (w1 ORDER BY g)", read=dialect)
    written = sql.duckdb_sql(statement)
    assert "w2 AS (PARTITION BY p ORDER BY g NULLS" in written and "w1 AS (PARTITION BY p)" in written
    assert "OVER (w2 ROWS" in written and "OVER w1" in written and "w2 AS (w1" in statement.sql("duckdb")


def test_a_window_clause_with_no_chain_is_not_copied():
    statement = sqlglot.parse_one("SELECT rank() OVER w FROM t WINDOW w AS (ORDER BY g)", read="duckdb")
    assert sql._window_chains_resolved(statement) is statement


# WR-176: DuckDB 2.0 refused a window naming one written after it, with no cast anywhere; Spark takes any order
@pytest.mark.parametrize(("code", "want"), [
    (f"SELECT x, sum(g) OVER w2 {P} WINDOW w2 AS (w1 ORDER BY g), {P1} ORDER BY x", [["1", 2], ["2", 2], ["3", 2]]),
    (f"SELECT x, sum(g) OVER (w2 {F}) {P} WINDOW w2 AS (w1 ORDER BY g), {P1} ORDER BY x", [["1", 2], ["2", 1], ["3", 2]]),
    (f"SELECT x, sum(g) OVER w1 {P} WINDOW w1 AS (w0 ORDER BY g), w0 AS (PARTITION BY x > '1') ORDER BY x",
     [["1", 2], ["2", 2], ["3", 2]]),
])
def test_a_chain_listed_child_first_binds(code, want, tmp_path, monkeypatch):
    # a notebook's spark.sql: on the Databricks path every key holds a VARIANT stop, so the chain was written out
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    from fabric_desktop.notebook import Kernel
    assert [list(row) for row in Kernel().namespace["spark"].sql(code).collect()] == want
    assert rows(code) == want
