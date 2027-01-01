"""conv() with a base that changes from row to row (WR-1223).

conv summed its digits with a LIST_REDUCE that had a start value, and read the base from the row outside it. On
DuckDB 1.5, such a LIST_REDUCE reads that captured base from the wrong row once an earlier row's digit list was
empty, so conv('ffffffffffffffff0', f, 10) over rows f = 10, 16 gave 166666666666666650 for the 16 row (the
digits read in base 10), where Spark saturates (Spark SQL) or stops (Databricks SQL). Answers are Spark's
NumberConverter's, worked out by hand in _spark_conv below."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ROWS = [(1, "ffffffffffffffff0", 10, 10), (2, "ffffffffffffffff0", 16, 10), (3, "z1", 2, 16), (4, "z1", 36, 16),
        (5, "101", 2, 10), (6, "101", 10, 10), (7, "-17", 8, 10), (8, "-17", 8, -10), (9, "zz", 10, 36), (10, "7f", 16, 2),
        (11, "", 16, 10), (12, "12", 3, 36)]


def _spark_conv(text: str, base: int, to: int) -> str | None:
    """Spark's conv with ANSI off: digits up to the first invalid one, unsigned 64-bit, saturating."""
    text = text.strip(" ")
    if not text:
        return None
    neg = text.startswith("-")
    value = 0
    for c in (text[1:] if neg else text).upper():
        d = DIGITS.find(c)
        if d < 0 or d >= base:
            break
        value = min(value * base + d, 2**64)
    value = min(value, 2**64 - 1)
    if to > 0:
        v, minus = ((value if not neg else (2**64 - 1 if value >= 2**63 else (2**64 - value) % 2**64)), False)
    else:
        minus = neg or value >= 2**63
        v = 2**64 - value if value >= 2**63 else value
    out = ""
    while True:
        v, r = divmod(v, abs(to))
        out = DIGITS[r] + out
        if not v:
            break
    return ("-" if minus else "") + out


@pytest.fixture(scope="module")
def session():
    session = local_sql.DuckDBSession(SessionConfig("nb"))
    values = ", ".join(f"({i}, '{s}', {f}, {t})" for i, s, f, t in ROWS)
    session.execute(CellRequest(f"CREATE TABLE c AS SELECT * FROM VALUES {values} AS v(i, s, f, t)", "sql", "spark"))
    yield session
    session.close()


def _rows(session, code, dialect):
    result = session.execute(CellRequest(code, "sql", dialect))
    output = result.outputs[-1] if result.outputs else {}
    assert result.status == "ok", output
    return [list(r) for r in output["rows"]]


def test_a_base_from_each_row_as_spark_sql(session):
    got = _rows(session, "SELECT i, conv(s, f, t) FROM c ORDER BY i", "spark")
    assert got == [[i, _spark_conv(s, f, t)] for i, s, f, t in ROWS]
    assert got[1] == [2, "18446744073709551615"], "saturates, as Spark, instead of reading the digits in base 10"
    assert got[3] == [4, "4ED"]


@pytest.mark.parametrize("order", ["i", "i DESC", "f, i", "t DESC, i"])
def test_row_order_doesnt_change_the_answers(session, order):
    got = dict(map(tuple, _rows(session, f"SELECT i, conv(s, f, t) FROM c ORDER BY {order}", "spark")))
    assert got == {i: _spark_conv(s, f, t) for i, s, f, t in ROWS}


def test_databricks_sql_reads_each_rows_base_and_stops_on_the_row_past_a_long(session):
    fits = "SELECT i, conv(s, f, t) FROM c WHERE i <> 2 ORDER BY i"
    assert _rows(session, fits, "databricks") == [[i, _spark_conv(s, f, t)] for i, s, f, t in ROWS if i != 2]
    result = session.execute(CellRequest("SELECT i, conv(s, f, t) FROM c ORDER BY i", "sql", "databricks"))
    assert result.status == "error" and "[ARITHMETIC_OVERFLOW] Overflow in function conv()" in result.outputs[-1]["evalue"]


def test_a_base_from_a_subquery_column_and_a_literal_number(session):
    got = _rows(session, "SELECT b, conv('1z', b, 10) FROM VALUES (10), (36), (2), (16) AS v(b) ORDER BY b", "spark")
    assert got == [[b, _spark_conv("1z", b, 10)] for b in (2, 10, 16, 36)]
