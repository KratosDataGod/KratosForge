"""Fuzz round 8, Databricks SQL (answers are PySpark 3.5.5's, ANSI on for Databricks SQL and off for Spark SQL).

WR-1088: a TINYINT or SMALLINT beside an int literal kept the small type, as DuckDB sizes the literal to the other
side: CAST(1 AS TINYINT) + 1 was a tinyint and CAST(127 AS TINYINT) * 3 stopped with DuckDB's overflow, where
Spark's int literal makes the sum an int (381). Spark SQL widened already, except inside try_add and in a filter,
where its sums don't wrap around, and in %, where CAST(1 AS TINYINT) % 2 was a tinyint.

WR-1210: Databricks SQL's datediff(end, start) was a bigint (Spark's is an int): the Databricks dialect reads it
with a DAY unit, which the int cast skipped.

WR-1211: trunc and date_trunc with a unit Spark doesn't take are NULL with ANSI on too; Databricks SQL stopped
with DuckDB's 'extract specifier not recognized', and read trunc(d, 'Q') as QUARTER."""

from __future__ import annotations

import pytest

from fabric_desktop import sql
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    session.execute(CellRequest("CREATE TABLE t AS SELECT 7 AS i, DATE '2024-01-02' AS dt", "sql", "spark"))
    yield session
    session.close()


def _row(session, code, dialect):
    result = session.execute(CellRequest(f"SELECT {code} FROM t", "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    if result.status != "ok":
        return "error: " + str(output.get("evalue") or output.get("text"))
    return [str(v) if v is not None else None for v in output["rows"][0]]


BOTH = pytest.mark.parametrize("dialect", ["spark", "databricks"])


@BOTH
@pytest.mark.parametrize("code, want", [
    ("typeof(CAST(1 AS TINYINT) + 1), CAST(1 AS TINYINT) + 1", ["int", "2"]),
    ("typeof(CAST(1 AS SMALLINT) * 2)", ["int"]),
    ("CAST(127 AS TINYINT) * 3", ["381"]),
    ("CAST(32767 AS SMALLINT) + 1", ["32768"]),
    ("typeof(CAST(1 AS TINYINT) - 1), CAST(-128 AS TINYINT) - 1", ["int", "-129"]),
    ("typeof(1 + CAST(i AS TINYINT)), 1 + CAST(i AS TINYINT)", ["int", "8"]),
    ("typeof(CAST(i AS TINYINT) * 100), CAST(i AS TINYINT) * 100", ["int", "700"]),
    ("typeof(CAST(i AS SMALLINT) - 40000), CAST(i AS SMALLINT) - 40000", ["int", "-39993"]),
    ("typeof(CAST(i AS TINYINT) + 3000000000), CAST(i AS TINYINT) + 3000000000", ["bigint", "3000000007"]),
    ("typeof(CAST(1 AS TINYINT) + -1), typeof(CAST(1 AS TINYINT) + (2))", ["int", "int"]),
    ("typeof(CAST(i AS TINYINT) + i), typeof(CAST(i AS TINYINT) + CAST(1 AS SMALLINT))", ["int", "smallint"]),
    ("typeof(CAST(1 AS TINYINT) + 1L), typeof(CAST(1 AS TINYINT) + 1.5)", ["bigint", "decimal(5,1)"]),
    ("sum(CAST(i AS TINYINT) * 100), typeof(sum(CAST(i AS TINYINT) * 100))", ["700", "bigint"]),
    ("typeof(try_add(CAST(1 AS TINYINT), 1)), try_add(CAST(127 AS TINYINT), 1)", ["int", "128"]),
    ("try_multiply(CAST(127 AS TINYINT), 3), try_subtract(CAST(-128 AS TINYINT), 1)", ["381", "-129"]),
    ("typeof(try_multiply(CAST(1 AS SMALLINT), 2)), try_multiply(CAST(32767 AS SMALLINT), 2)", ["int", "65534"]),
])
def test_small_int_beside_an_int_literal_is_an_int(session, code, want, dialect):
    assert _row(session, code, dialect) == want


@BOTH
def test_small_int_sum_in_a_filter_is_an_int(session, dialect):
    result = session.execute(CellRequest("SELECT CAST(i AS TINYINT) * 100 AS a FROM t WHERE CAST(i AS TINYINT) * 100 > 600",
                                         "sql", dialect))
    assert result.status == "ok", result.outputs
    assert result.outputs[-1]["rows"] == [[700]]


def test_databricks_two_small_ints_still_stop_on_overflow(session):
    # Spark stops too ([BINARY_ARITHMETIC_OVERFLOW] 100S + 100S): both sides are one type, so DuckDB's own stays
    assert _row(session, "CAST(100 AS TINYINT) + CAST(100 AS TINYINT)", "databricks").startswith("error:")


def test_spark_sql_two_small_ints_still_wrap(session):
    assert _row(session, "typeof(CAST(100 AS TINYINT) + CAST(100 AS TINYINT)), "
                         "CAST(100 AS TINYINT) + CAST(100 AS TINYINT)", "spark") == ["tinyint", "-56"]


@BOTH
@pytest.mark.parametrize("code, want", [
    ("typeof(datediff(DATE'2024-01-31', DATE'2024-01-01')), datediff(DATE'2024-01-31', DATE'2024-01-01')",
     ["int", "30"]),
    ("typeof(date_diff(DATE'2024-01-31', DATE'2024-01-01'))", ["int"]),
    ("typeof(datediff(dt, DATE'2023-01-01')), datediff(dt, DATE'2023-01-01')", ["int", "366"]),
    ("typeof(datediff(DAY, DATE'2024-01-01', DATE'2024-01-31')), datediff(DAY, DATE'2024-01-01', DATE'2024-01-31')",
     ["bigint", "30"]),
    ("typeof(timestampdiff(MONTH, DATE'2024-01-01', DATE'2024-03-31'))", ["bigint"]),
])
def test_datediff_is_an_int(session, code, want, dialect):
    assert _row(session, code, dialect) == want


def test_databricks_datediff_product_stops_past_an_int(session):
    # Spark: [ARITHMETIC_OVERFLOW] integer overflow; it gave 64424509410 as a bigint
    assert _row(session, "datediff(DATE'2024-01-31', DATE'2024-01-01') * 2147483647", "databricks").startswith("error:")


@BOTH
@pytest.mark.parametrize("code, want", [
    (("trunc(DATE'2024-02-29', 'Q'), trunc(DATE'2024-02-29', 'QUARTER'), trunc(DATE'2024-02-29', 'MM'), "
     "trunc(DATE'2024-02-29', 'WEEK'), trunc(DATE'2024-02-29', 'YY')"),
     [None, "2024-01-01", "2024-02-01", "2024-02-26", "2024-01-01"]),
    (("trunc(DATE'2024-02-29', 'q'), trunc(DATE'2024-02-29', 'mon'), trunc(DATE'2024-02-29', 'D'), "
     "trunc(DATE'2024-02-29', 'DD'), trunc(DATE'2024-02-29', 'HOUR')"),
     [None, "2024-02-01", None, None, None]),
    ("trunc(DATE'2024-02-29', 'bogus'), trunc(DATE'2024-02-29', NULL), typeof(trunc(DATE'2024-02-29', 'Q'))",
     [None, None, "date"]),
    ("trunc(dt, 'Q'), trunc(dt, 'quarter')", [None, "2024-01-01"]),
    (("CAST(date_trunc('Q', TIMESTAMP'2024-02-29 10:11:12') AS STRING), "
     "CAST(date_trunc('bogus', TIMESTAMP'2024-02-29 10:11:12') AS STRING), "
     "CAST(date_trunc('D', TIMESTAMP'2024-02-29 10:11:12') AS STRING), "
     "CAST(date_trunc('DD', TIMESTAMP'2024-02-29 10:11:12') AS STRING)"),
     [None, None, None, "2024-02-29 00:00:00"]),
])
def test_trunc_unit_spark_doesnt_take_is_null(session, code, want, dialect):
    assert _row(session, code, dialect) == want


@pytest.mark.parametrize("databricks", [False, True])
def test_widened_sums_grow_linearly(databricks):
    def size(depth):
        expression = "CAST(i AS TINYINT)"
        for _ in range(depth):
            expression = f"({expression} + 1)"
        query = f"SELECT {expression} FROM t"
        statement = local_sql._databricks(query)[0] if databricks else sql.parse(query)[0]
        return len(statement.sql("duckdb"))
    step = size(16) - size(8)
    assert size(32) - size(16) <= 2 * step + 64


@BOTH
@pytest.mark.parametrize("code, want", [
    ("typeof(CAST(1 AS TINYINT) % 2), CAST(7 AS TINYINT) % 2, CAST(-7 AS TINYINT) % 3", ["int", "1", "-1"]),
    ("typeof(CAST(i AS TINYINT) % 4), CAST(i AS TINYINT) % 4, typeof(i % CAST(4 AS TINYINT)), i % CAST(4 AS TINYINT)",
     ["int", "3", "int", "3"]),
    ("typeof(CAST(i AS TINYINT) % CAST(4 AS TINYINT)), typeof(CAST(i AS TINYINT) % 4L), CAST(i AS TINYINT) % 4L",
     ["tinyint", "bigint", "3"]),
    ("typeof(pmod(CAST(7 AS TINYINT), 2)), pmod(CAST(-7 AS TINYINT), 3), typeof(mod(CAST(7 AS TINYINT), 2))",
     ["int", "2", "int"]),
])
def test_small_int_remainder_by_an_int_is_an_int(session, code, want, dialect):
    assert _row(session, code, dialect) == want


def test_spark_sql_small_int_remainder_by_zero_is_null(session):
    assert _row(session, "CAST(7 AS TINYINT) % 0, CAST(7 AS SMALLINT) % CAST(0 AS INT), "
                         "typeof(CAST(7 AS SMALLINT) % 0)", "spark") == [None, None, "int"]
