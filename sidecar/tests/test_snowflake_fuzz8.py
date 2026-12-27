"""Fuzz round 8 (/mnt/project-files/fuzz/round8-snowflake.md): NUMBER values that DuckDB widened, rounded or
turned to floating point where Snowflake keeps a fixed-point NUMBER.

WR-1174: FLOOR and CEIL keep their input's type. DuckDB's FLOOR of a whole number is a DOUBLE, so
FLOOR(9007199254740993) lost its last digit and arithmetic after it went floating point."""

from __future__ import annotations

import time
from decimal import Decimal

import duckdb
import pytest

from fabric_desktop import snowflake_sql as sf, snowflake_udf


@pytest.fixture(scope="module")
def con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    snowflake_udf.register(con)
    return con


def _one(con, code: str) -> object:
    translation = sf.translate(code)
    assert translation.runnable, translation.first_refusal()
    return con.execute(translation.duckdb_sql).fetchall()[0][0]


@pytest.mark.parametrize("code, want", [
    ("SELECT FLOOR(9007199254740993)", 9007199254740993),
    ("SELECT CEIL(9007199254740993)", 9007199254740993),
    ("SELECT CEIL(35764)", 35764),
    ("SELECT FLOOR(-12485) + 0.1 + 0.2", Decimal("-12484.7")),
    ("SELECT FLOOR(1.25)", Decimal("1")),
    ("SELECT FLOOR(-1.25)", Decimal("-2")),
    ("SELECT CEIL(-1.25)", Decimal("-1")),
    ("SELECT CEIL(1.25)", Decimal("2")),
    ("SELECT FLOOR(-1.5::FLOAT)", -2.0),
    ("SELECT CEIL(-1.5::FLOAT)", -1.0),
    ("SELECT FLOOR(NULL)", None),
])
def test_floor_and_ceil_keep_the_type(con, code: str, want: object) -> None:
    got = _one(con, code)
    assert got == want and type(got) is type(want)


def test_nested_floor_grows_linearly() -> None:
    def size(depth: int) -> int:
        code = "x"
        for _ in range(depth):
            code = f"FLOOR({code})"
        return len(sf.translate(f"SELECT {code} FROM t").duckdb_sql)
    four, eight, sixteen = size(4), size(8), size(16)
    assert sixteen - eight <= 2 * (eight - four) + 200

    def took(depth: int) -> float:
        code = "x"
        for _ in range(depth):
            code = f"CEIL({code})"
        start = time.thread_time()
        for _ in range(8):
            sf.translate(f"SELECT {code} FROM t")
        return time.thread_time() - start
    assert min(took(16) for _ in range(2)) < 8 * min(took(4) for _ in range(2)) + 0.1
