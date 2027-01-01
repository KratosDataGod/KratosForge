"""Fuzz round 8 (/mnt/project-files/fuzz/round8-snowflake.md): NUMBER values that DuckDB widened, rounded or
turned to floating point where Snowflake keeps a fixed-point NUMBER.

WR-1171: a NUMBER(38, 0) value (a plain NUMBER column) beside a decimal in CASE, IFF, COALESCE, NVL, GREATEST,
LEAST or a UNION keeps the decimal's scale. DuckDB's common type of DECIMAL(38, 0) and DECIMAL(10, 2) has no
room for it, so COALESCE(k, d) gave 1 for 1.25.

WR-1172: / of NUMBER columns of a known table is Snowflake's fixed-point NUMBER, not a DOUBLE.

WR-1173: AVG, MEDIAN and PERCENTILE_CONT of a NUMBER are exact NUMBERs, not DOUBLEs.

WR-1174: FLOOR and CEIL keep their input's type. DuckDB's FLOOR of a whole number is a DOUBLE, so
FLOOR(9007199254740993) lost its last digit and arithmetic after it went floating point."""

from __future__ import annotations

import datetime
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


_TABLE = "CREATE TEMP TABLE t (n NUMBER, d NUMBER(10,2), k NUMBER(38,0), i INT); INSERT INTO t VALUES (5, 1.25, NULL, 7);"


@pytest.fixture(scope="module")
def table() -> tuple[duckdb.DuckDBPyConnection, dict]:
    con = duckdb.connect()
    snowflake_udf.register(con)
    made = sf.translate(_TABLE)
    con.execute(made.duckdb_sql)
    return con, dict(made.tables)


@pytest.mark.parametrize("code, want", [
    ("SELECT COALESCE(k, d) FROM t", [Decimal("1.25")]),
    ("SELECT NVL(k, d) FROM t", [Decimal("1.25")]),
    ("SELECT IFF(n > 9, n, d) FROM t", [Decimal("1.25")]),
    ("SELECT CASE WHEN n > 9 THEN n ELSE d END FROM t", [Decimal("1.25")]),
    ("SELECT LEAST(n, d) FROM t", [Decimal("1.25")]),
    ("SELECT d FROM t UNION ALL SELECT n FROM t", [Decimal("1.25"), Decimal("5.00")]),
    ("SELECT MAX(x) FROM (SELECT n x FROM t UNION ALL SELECT d * 10 FROM t)", [Decimal("12.50")]),
    ("SELECT IFF(1 > 2, CAST(10.39 AS NUMBER(38,0)), 10.965)", [Decimal("10.965")]),
    ("SELECT GREATEST(CAST(1 AS NUMBER(38,0)), 1.25)", [Decimal("1.25")]),
    ("SELECT COALESCE(n, k) FROM t", [Decimal("5")]),  # no scale: left as it is
    ("SELECT COALESCE(i, d) FROM t", [Decimal("7.00")]),
])
def test_a_whole_number_beside_a_decimal_keeps_the_scale(table, code: str, want: list[object]) -> None:
    con, tables = table
    translation = sf.translate(code, tables=tables)
    assert translation.runnable, translation.first_refusal()
    assert [row[0] for row in con.execute(translation.duckdb_sql).fetchall()] == want


def test_the_session_catalog_gives_number_kinds(table) -> None:
    con, _ = table
    assert dict(sf.session_tables(con)[("main", "t")])["d"] == "NUMBER(10,2)"


_DIVIDE = ("CREATE TEMP TABLE q (n NUMBER, d NUMBER(10,2), b NUMBER(38,2), i INT, z NUMBER); "
           "INSERT INTO q VALUES (1, 2.00, 123456789012345678901234.56, 7, 0);")


@pytest.fixture(scope="module")
def divide() -> tuple[duckdb.DuckDBPyConnection, dict]:
    con = duckdb.connect()
    snowflake_udf.register(con)
    made = sf.translate(_DIVIDE)
    con.execute(made.duckdb_sql)
    return con, dict(made.tables)


@pytest.mark.parametrize("code, want", [
    ("SELECT n / 3 FROM q", Decimal("0.333333")),
    ("SELECT (n / 3) * 3 FROM q", Decimal("0.999999")),
    ("SELECT n / 3 = 0.333333 FROM q", True),
    ("SELECT b / d FROM q", Decimal("61728394506172839450617.28000000")),
    ("SELECT i / 2 FROM q", Decimal("3.500000")),
    ("SELECT n / d / 3 FROM q", Decimal("0.166666666667")),
    ("SELECT DIV0(n, z) FROM q", Decimal("0.000000")),
])
def test_number_columns_divide_as_number(divide, code: str, want: object) -> None:
    con, tables = divide
    translation = sf.translate(code, tables=tables)
    assert translation.runnable, translation.first_refusal()
    assert con.execute(translation.duckdb_sql).fetchall() == [(want,)]


def test_number_column_division_by_zero_stops(divide) -> None:
    con, tables = divide
    with pytest.raises(duckdb.Error, match="Division by zero"):
        con.execute(sf.translate("SELECT n / z FROM q", tables=tables).duckdb_sql).fetchall()


_GROUPS = ("CREATE TEMP TABLE r (g INT, n NUMBER, d NUMBER(10,2), f FLOAT); "
           "INSERT INTO r VALUES (1, 1, 0.10, 0.1), (1, 2, 0.20, 0.2), (2, 2, NULL, NULL);")


@pytest.fixture(scope="module")
def groups() -> tuple[duckdb.DuckDBPyConnection, dict]:
    con = duckdb.connect()
    snowflake_udf.register(con)
    made = sf.translate(_GROUPS)
    con.execute(made.duckdb_sql)
    return con, dict(made.tables)


@pytest.mark.parametrize("code, want", [
    ("SELECT AVG(column1) * 3 FROM VALUES (0.1),(0.2)", [(Decimal("0.45"),)]),
    ("SELECT AVG(column1) FROM VALUES (12345678901234567.11),(12345678901234567.12)",
     [(Decimal("12345678901234567.115"),)]),
    ("SELECT AVG(column1) FROM VALUES (1),(2),(2)", [(Decimal("1.666667"),)]),
    ("SELECT FLOOR(AVG(column1) * 1000000) FROM VALUES (1),(2),(2)", [(Decimal("1666667"),)]),
    ("SELECT MEDIAN(column1) = 0.15 FROM VALUES (0.1),(0.2)", [(True,)]),
    ("SELECT MEDIAN(column1) FROM VALUES (12345678901234567.11),(12345678901234567.13)",
     [(Decimal("12345678901234567.12"),)]),
    ("SELECT MEDIAN(column1) FROM VALUES (1),(5),(2)", [(Decimal("2"),)]),
    ("SELECT PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY column1) FROM VALUES (1),(2),(3),(4)", [(Decimal("1.75"),)]),
    ("SELECT PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY column1 DESC) FROM VALUES (1),(2),(3),(4)",
     [(Decimal("3.25"),)]),
    ("SELECT g, AVG(n), AVG(d), MEDIAN(d) FROM r GROUP BY g ORDER BY g",
     [(1, Decimal("1.5"), Decimal("0.15"), Decimal("0.15")), (2, Decimal("2"), None, None)]),
    ("SELECT n, AVG(n) OVER (PARTITION BY g) FROM r ORDER BY g, n",
     [(Decimal("1"), Decimal("1.5")), (Decimal("2"), Decimal("1.5")), (Decimal("2"), Decimal("2"))]),
    ("SELECT AVG(DISTINCT n) FROM r", [(Decimal("1.5"),)]),
    ("SELECT AVG(n), MEDIAN(d) FROM r WHERE g = 9", [(None, None)]),
    ("SELECT AVG(n / 3) FROM r", [(Decimal("0.555555666667"),)]),
    ("SELECT MEDIAN(n / 3), PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY n / 3) FROM r",
     [(Decimal("0.666667"), Decimal("0.666667"))]),
    ("SELECT MEDIAN(column1) FROM VALUES (NULL), (3), (1), (NULL)", [(Decimal("2"),)]),
])
def test_number_averages_are_exact(groups, code: str, want: list[tuple[object, ...]]) -> None:
    con, tables = groups
    translation = sf.translate(code, tables=tables)
    assert translation.runnable, translation.first_refusal()
    assert con.execute(translation.duckdb_sql).fetchall() == want


def test_an_average_keeps_snowflakes_division_scale(groups) -> None:
    con, tables = groups
    got = con.execute(sf.translate("SELECT AVG(column1) FROM VALUES (1),(2)", tables=tables).duckdb_sql).fetchall()
    assert str(got[0][0]) == "1.500000"  # the input's scale plus 6, as the docs' AVG of integers prints


def test_a_float_average_is_left_a_float(groups) -> None:
    con, tables = groups
    got = con.execute(sf.translate("SELECT AVG(f) FROM r", tables=tables).duckdb_sql).fetchall()
    assert isinstance(got[0][0], float)


@pytest.mark.parametrize("code, want", [  # WR-1170: ADD_MONTHS read once keeps its answers and types
    ("SELECT ADD_MONTHS(LAST_DAY('2024-02-10'::DATE), 1)", (datetime.date(2024, 3, 31), "DATE")),
    ("SELECT ADD_MONTHS(DATE_TRUNC('month', '2024-01-31'::DATE), 1)", (datetime.date(2024, 2, 1), "DATE")),
    ("SELECT ADD_MONTHS('2024-01-31'::DATE, 1.5 + 0)", (datetime.date(2024, 3, 31), "DATE")),
    ("SELECT ADD_MONTHS(TO_TIMESTAMP('2024-01-31 10:00:00'), 1 + 0)",
     (datetime.datetime(2024, 2, 29, 10, 0), "TIMESTAMP_NTZ")),
])
def test_add_months_read_once_keeps_the_answer(con, code: str, want: tuple[object, str]) -> None:
    value = con.execute(sf.translate(code).duckdb_sql).fetchall()[0][0]
    kind = con.execute(sf.translate(code.replace("SELECT ", "SELECT TYPEOF(", 1) + ")").duckdb_sql).fetchall()[0][0]
    assert (value, kind) == want


def test_nested_add_months_grows_linearly() -> None:
    def nested(depth: int) -> str:
        expr = "d"
        for _ in range(depth):
            expr = f"ADD_MONTHS(DATE_TRUNC('month', {expr}), 1)"
        return f"SELECT {expr} FROM t"
    sizes = [len(sf.translate(nested(depth)).duckdb_sql) for depth in (4, 8, 12)]
    assert sizes[2] - sizes[1] <= 2.2 * (sizes[1] - sizes[0]), sizes


@pytest.mark.parametrize("code, want", [  # re-fuzz of round 8
    # WR-1175: DuckDB's % of DECIMAL(10, 4) and DECIMAL(38, 1) has no common decimal and went through a DOUBLE
    ("SELECT MOD((831.20 * (-473.82)), CAST(-563.0 AS NUMBER(38,1)))", Decimal("-302.1840")),
    ("SELECT (831.20 * (-473.82)) % CAST(-563.0 AS NUMBER(38,1))", Decimal("-302.1840")),
    ("SELECT MOD(831.20 * (-473.82), ROUND(CEIL(4.784), -1))", Decimal("-9.1840")),
    ("SELECT MOD(7, ROUND(CEIL(4.784), -1))", Decimal("7")),
    # WR-1176: NULLIF and ABS keep their argument's NUMBER type beside a decimal
    ("SELECT NVL(NULLIF(CAST(1 AS NUMBER(38,0)), CAST(1 AS NUMBER(38,0))), ABS(67.809 * 99620))",
     Decimal("6755132.580")),
    (("SELECT NVL(NULLIF(CAST(CEIL(1190) AS NUMBER(38,3)), CAST(CEIL(1190) AS NUMBER(38,3))), "
      "ABS(-2.185) * (-748.7 + -377.42))"), Decimal("-2460.57220")),
    ("SELECT 95982 * 54545", Decimal("5235338190")),
])
def test_refuzz_numbers_stay_exact(con, code: str, want: object) -> None:
    got = con.execute(sf.translate(code).duckdb_sql).fetchall()[0][0]
    assert isinstance(got, Decimal) and got == want and str(got) == str(want)


@pytest.mark.parametrize("code, want", [  # second re-fuzz of round 8
    # WR-1177: CASE, IFF, NVL and MOD have one NUMBER type wherever they sit, so the branches around them keep scale
    ("SELECT MOD(NVL(NULLIF(92.75, 92.75), 11515), CAST(56.297 AS NUMBER(38,1)))", Decimal("29.80")),
    ("SELECT MOD(CAST(-68666 AS NUMBER(38,0)), CASE WHEN -37576 = 5315.9 THEN 1 ELSE 5315.9 END)", Decimal("-4875.2")),
    ("SELECT NVL(NULLIF(ROUND(-363.1, -1), ROUND(-363.1, -1)), NVL(NULLIF(4083.1, 4083.1), 18.459))",
     Decimal("18.459")),
    (("SELECT TRUNC(NVL(NULLIF(CAST(54502 AS NUMBER(38,0)), CAST(54502 AS NUMBER(38,0))), "
      "IFF(-3225 > 6461.9, -3225, 6461.9)), 1)"), Decimal("6461.9")),
    (("SELECT IFF(MOD(91.028, -26246) > CAST(-57.70 AS NUMBER(38,1)), MOD(91.028, -26246), "
      "CAST(-57.70 AS NUMBER(38,1)))"), Decimal("91.028")),
    ("SELECT DIV0(IFF(-52376 > 460, -52376, 460), (-30843) * TRUNC(53.654, -2))", Decimal("0")),
    # WR-1178: whole-number and decimal products past 32 bits or 18 digits are worked out in 38 digits
    ("SELECT (ROUND(95982, 0) * FLOOR(54545))", Decimal("5235338190")),
    ("SELECT (ABS(-89168) * CASE WHEN 56802 = -73417 THEN 1 ELSE -73417 END)", Decimal("-6546447056")),
    ("SELECT (76094 * 91148)", Decimal("6935815912")),
    ("SELECT ((679.69 * (-30026)) * (409.68 * 38040))", Decimal("-318048705095064.7680")),
])
def test_second_refuzz_numbers_stay_exact(con, code: str, want: Decimal) -> None:
    got = con.execute(sf.translate(code).duckdb_sql).fetchall()[0][0]
    assert isinstance(got, Decimal) and got == want


def test_a_long_product_chain_adds_no_levels() -> None:
    sql = sf.translate("SELECT " + " * ".join(["99999999999999999999"] * 400)).duckdb_sql
    assert sql.count("CAST(") <= 401
