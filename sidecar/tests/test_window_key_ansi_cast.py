"""DuckDB 2.0 binds no volatile window key, and the ERROR() of an ANSI cast is volatile, so a Databricks cell with
rank() OVER (ORDER BY CAST(x AS INT)) failed to bind there ("ORDER BY window expressions cannot be volatile") while
DuckDB 1.5 ran it. The key now keeps its value, and a malformed value still stops the query as Spark does when it
sorts, whatever LIMIT or QUALIFY keeps."""

from __future__ import annotations

import duckdb
import pytest
import sqlglot

from fabric_desktop import databricks_coverage, sql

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
])
def test_a_malformed_key_still_stops(code):
    with pytest.raises(duckdb.Error, match=r"\[CAST_INVALID_INPUT\] The value 'a'"):
        rows(code)


def test_a_try_cast_key_and_a_query_without_error_are_left_as_written():
    statement = sqlglot.parse_one("SELECT rank() OVER (ORDER BY TRY_CAST(x AS INT)) FROM t", read="duckdb")
    assert sql._window_keys_without_error(statement) is statement
    stopping = sqlglot.parse_one("SELECT ERROR('e'), rank() OVER (ORDER BY x) FROM t", read="duckdb")
    assert sql._window_keys_without_error(stopping) is stopping


def test_only_the_key_s_error_turns_to_null():
    statement = sqlglot.parse_one(
        "SELECT sum(CASE WHEN y THEN ERROR('a') END) OVER (PARTITION BY p ORDER BY CASE WHEN x THEN ERROR('b') END) "
        "FROM t", read="duckdb")
    written = sql.duckdb_sql(statement)
    assert written.count("ERROR('a')") == 1 and written.count("ERROR('b')") == 1  # once, in the count
    assert "COUNT(CASE WHEN x THEN ERROR('b') END) OVER (PARTITION BY p) < 0" in written
    assert "ORDER BY CASE WHEN x THEN NULL END" in written
    assert "ERROR" in statement.sql("duckdb")  # the caller's statement is not changed


def test_a_named_window_is_left_as_it_is():
    statement = sqlglot.parse_one(
        "SELECT rank() OVER w FROM t WINDOW w AS (ORDER BY CASE WHEN x THEN ERROR('b') END)", read="duckdb")
    assert sql._window_keys_without_error(statement) is statement
