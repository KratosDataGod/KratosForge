"""WR-1330: decimal arithmetic whose exact digits don't fit DuckDB's 38 is worked out exactly, as T-SQL does.

Fuzz round 8 (R8-T4) found decimal(25,20) * decimal(25,20), decimal(38,37) * decimal(38,37), a sum with a
decimal(38,37) side and a decimal AVG worked out in floating point: the scale was right, but the digits were wrong
after about the 16th. T-SQL works the exact result out and reduces it to decimal(38, s) (data-types/precision-scale-
and-length-transact-sql); a product, sum or difference is rounded at that scale, and a quotient is cut toward zero,
as the local engine's native division cuts it. Such values now go through ``__kf_decimal_exact``, a function every
connection that runs translated T-SQL has (duckdb_functions, registered by keep_try_cast); the rest stays native SQL.
Every query reads only its own values, so tests/tsql_coverage.py can run each one alone.
"""

from __future__ import annotations

from decimal import Decimal

import duckdb
import pytest

from fabric_desktop.duckdb_functions import DECIMAL_EXACT, decimal_exact
from fabric_desktop.duckdb_rows import keep_try_cast
from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata.tsql import translate

_X = "CAST(1.23456789012345678901 AS DECIMAL(25, 20))"

# (case, T-SQL, T-SQL's first cell as text). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("decimal(25,20) * decimal(25,20) is exact at scale 27", f"SELECT {_X} * {_X}", "1.524157875323883675043743357"),
    ("decimal(38,37) * decimal(38,37) is exact",
     "SELECT CAST(0.1 AS DECIMAL(38, 37)) * CAST(0.1 AS DECIMAL(38, 37))", "0.01000000000000000000000000000000000"),
    ("decimal(5,2) + decimal(38,37) rounds at scale 35",
     "SELECT CAST(123.98 AS DECIMAL(5, 2)) + CAST(-1.9876543210987654321098765432109876543 AS DECIMAL(38, 37))",
     "121.99234567890123456789012345678901235"),
    ("AVG of decimal(38,30) is the exact SUM over the COUNT",
     "SELECT AVG(x) FROM (SELECT CAST(1.1 AS DECIMAL(38, 30)) x UNION ALL SELECT CAST(2.2 AS DECIMAL(38, 30))) t",
     "1.650000000000000000000000000000"),
    ("AVG of decimal(10,2) has scale 6 and is cut toward zero",
     "SELECT AVG(x) FROM (VALUES (CAST(1.00 AS DECIMAL(10, 2))), (2.00), (2.00)) v(x)", "1.666666"),
    ("decimal(38,10) / decimal(5,2) too wide to move natively is exact",
     "SELECT CAST(7 AS DECIMAL(38, 0)) / CAST(-10.25 AS DECIMAL(5, 2))", "-0.682926"),
]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("exact") / "app" / "local-data")
    e = local.engine(local.create("Exact")["id"])
    e.execute("CREATE TABLE dbo.t (id INT, d DECIMAL(10,2), w DECIMAL(28,10))", dialect="tsql")
    e.execute("INSERT INTO dbo.t VALUES (1, 12.35, 123456.0123456789), (3, 0.05, 99.5)", dialect="tsql")
    yield e
    local.close_all()


def result(engine, sql):
    return engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_answer(engine, sql, want):
    r = result(engine, sql)
    assert str(r["rows"][0][0]) == want
    assert not any("floating point" in n for n in (r.get("translation") or {}).get("notes") or [])


@pytest.mark.parametrize("sql, want", [
    ("SELECT AVG(d) OVER (ORDER BY id) FROM dbo.t ORDER BY id", [["12.350000"], ["6.200000"]]),
    ("SELECT id, AVG(w) FROM dbo.t GROUP BY id ORDER BY id", [[1, "123456.0123456789"], [3, "99.5000000000"]]),
    ("SELECT AVG(DISTINCT d) FROM dbo.t", [["6.200000"]]),
    ("SELECT AVG(d) FROM dbo.t WHERE id > 9", [[None]]),
    ("SELECT w * w FROM dbo.t ORDER BY id", [["15241386984.296421"], ["9900.250000"]]),
])
def test_on_columns(engine, sql, want):
    got = result(engine, sql)["rows"]
    assert [[v if v is None or isinstance(v, int) else str(v) for v in row] for row in got] == want


def test_the_function_rounds_and_cuts_as_tsql():
    assert decimal_exact("*", "1.25", "0.1", 2) == "0.13"  # half away from zero
    assert decimal_exact("*", "-1.25", "0.1", 2) == "-0.13"
    assert decimal_exact("/", "-2", "3", 2) == "-0.66"  # toward zero
    assert decimal_exact("+", None, "1", 2) is None and decimal_exact("/", "1", "0", 2) is None


@pytest.mark.parametrize("args", [
    ("+", "1E+50000000", "0", -50000000),  # an exponent: decimal.Overflow before the bounds (Security pre-read)
    ("-", "1E+2", "1", 0),  # DuckDB writes a decimal without an exponent
    ("*", "1.5", "2", 39), ("*", "1.5", "2", -1),  # a scale outside 0..38
    ("*", "1" * 41, "2", 0),  # past 40 digits
    ("%", "1", "2", 0), ("*", "1.5", "abc", 0),
])
def test_only_what_the_translator_passes_is_worked_out(args):
    assert decimal_exact(*args) is None


@pytest.mark.parametrize("sql", ["SELECT __kf_decimal_exact('*', '1', '2', 0)",
                                 "SELECT __KF_DECIMAL_EXACT('+', '1', '2', 0)", "SELECT __kf_json_modify('{}')"])
def test_a_query_cant_call_the_engines_own_functions(sql):
    with pytest.raises(ValueError, match="is kept for the local engine's own use, so a query can't call it"):
        translate(sql)


def test_every_connection_keep_try_cast_makes_has_it():
    con = keep_try_cast(duckdb.connect())
    keep_try_cast(con)  # twice is fine
    assert con.execute(f"SELECT {DECIMAL_EXACT}('*', '0.5', '0.5', 3)").fetchone() == ("0.250",)


def test_the_academy_lab_connection_has_it():
    from fabric_desktop.academy import sqlprojlab
    con = sqlprojlab._connect()
    assert con.execute(f"SELECT {DECIMAL_EXACT}('+', '1', '2', 0)").fetchone() == ("3",)


def test_a_narrow_product_stays_native():
    (text,), _ = translate("SELECT d * d FROM dbo.t", {"dbo": {"t": {"d": "DECIMAL(10,2)"}}})
    assert DECIMAL_EXACT.upper() not in text.upper()


def test_nested_wide_arithmetic_grows_linearly():
    """Each side is read once, so each level adds about the same amount (it tripled before)."""
    columns = {"dbo": {"t": {"x": "DECIMAL(38,20)"}}}
    sizes = []
    for depth in (5, 6, 7, 8):
        sql = "x"
        for _ in range(depth):
            sql = f"({sql} * x)"
        sizes.append(len(translate(f"SELECT {sql} FROM dbo.t", columns)[0][0]))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) <= 2 * min(steps)


def test_a_value_past_38_digits_still_overflows(engine):
    with pytest.raises(Exception) as caught:
        result(engine, "SELECT CAST(1e37 AS DECIMAL(38, 0)) * CAST(1e37 AS DECIMAL(38, 0))")
    assert str(caught.value).startswith(
        "Msg 8115, Level 16: Arithmetic overflow error converting expression to data type numeric.")


_OVERFLOW_8115 = "Msg 8115, Level 16: Arithmetic overflow error converting expression to data type numeric."


def test_an_exact_result_too_wide_for_its_type_overflows_as_in_a_warehouse(engine):
    # (38,18) * (22,2) is decimal(38,6): a product with 41 whole digits doesn't fit, so 8115, not DuckDB's
    # conversion error for the exact text
    with pytest.raises(Exception) as caught:
        result(engine, "SELECT CAST(99999999999999999999.999999999999999999 AS DECIMAL(38,18)) "
                       "* CAST(99999999999999999999.99 AS DECIMAL(22,2))")
    assert str(caught.value).startswith(_OVERFLOW_8115)


def test_an_exact_result_that_just_fits_is_kept():
    con = keep_try_cast(duckdb.connect())
    sql = translate("SELECT CAST(9999999999999999999.999999999999999999 AS DECIMAL(38,18)) "
                    "* CAST(9.99 AS DECIMAL(22,2))", {})[0][0]
    assert con.execute(sql).fetchone()[0] == Decimal("99900000000000000000.000000")


@pytest.mark.parametrize("over", ["", " OVER ()"], ids=["aggregate", "window"])
def test_an_average_whose_sum_doesnt_fit_overflows_on_every_duckdb(tmp_path, over):
    # T-SQL sums in decimal(38, s): two values of 20 whole digits sum to 21, past (38,18)'s 20. DuckDB 2 stops in
    # its own words (turned into 8115); DuckDB 1.x carried the digit and answered, and now stops too.
    local = LocalData(tmp_path / "app" / "local-data")
    try:
        e = local.engine(local.create("Sum")["id"])
        e.execute("CREATE TABLE dbo.s (d DECIMAL(38,18))", dialect="tsql")
        e.execute("INSERT INTO dbo.s VALUES (55555555505555555550.555555555055555555), "
                  "(55555555505555555550.555555555055555555)", dialect="tsql")
        with pytest.raises(Exception) as caught:
            e.execute(f"SELECT AVG(d){over} FROM dbo.s", dialect="tsql")
        assert str(caught.value).startswith(_OVERFLOW_8115)
        e.execute("DELETE FROM dbo.s WHERE 1 = 1", dialect="tsql")
        e.execute("INSERT INTO dbo.s VALUES (55555555505555555550.5), (4444444444444444449.5)", dialect="tsql")
        rows = e.execute(f"SELECT AVG(d){over} FROM dbo.s", dialect="tsql")["rows"]
        assert {str(r[0]) for r in rows} == {"29999999975000000000.000000000000000000"}  # a sum that fits is kept
    finally:
        local.close_all()


_TWO_ROWS = ("(SELECT CAST(99999999999999999999.9 AS DECIMAL(38,18)) x UNION ALL "
             "SELECT CAST({} AS DECIMAL(38,18)) x) t")


@pytest.mark.parametrize("over", ["", " OVER ()"], ids=["aggregate", "window"])
def test_a_wide_decimal_sum_that_doesnt_fit_overflows_on_every_duckdb(engine, over):
    # 21 whole digits don't fit decimal(38,18): DuckDB 1.x answered with them, DuckDB 2 and T-SQL stop
    with pytest.raises(Exception) as caught:
        result(engine, f"SELECT SUM(x){over} FROM {_TWO_ROWS.format(1)}")
    assert str(caught.value).startswith(_OVERFLOW_8115)
    rows = result(engine, f"SELECT SUM(x){over} FROM {_TWO_ROWS.format(-1)}")["rows"]
    assert {str(r[0]) for r in rows} == {"99999999999999999998.900000000000000000"}


def test_a_narrow_decimal_sum_is_left_to_duckdb():
    out = translate("SELECT SUM(d) FROM dbo.t", {"dbo": {"t": {"d": "DECIMAL(28,2)"}}})[0][0]
    assert out == "SELECT SUM(d) FROM dbo.t"


def test_decimals_compare_exactly():
    assert Decimal(decimal_exact("*", "99999999999999999999.99999999999999999999", "1", 20)) == \
        Decimal("99999999999999999999.99999999999999999999")


@pytest.mark.parametrize("step, start", [("(({e})/2 + CAST(1.5 AS DECIMAL(5,1)))", "x"), ("({e} * d)", "d")],
                         ids=["integer-division-in-decimal-sum", "decimal-product-chain"])
def test_nested_decimal_arithmetic_grows_linearly(step, start):
    # Each side of a wide decimal + or * is read once (_fill_in_once): it used to be copied into both branches of
    # the size check, so these grew about threefold a level (70,071 characters at 6 levels)
    columns = {"dbo": {"t": {"x": "INT", "d": "DECIMAL(10,2)"}}}
    sql, sizes = start, []
    for _ in range(8):
        sql = step.format(e=sql)
        sizes.append(len(translate(f"SELECT {sql} FROM dbo.t", columns)[0][0]))
    steps = [b - a for a, b in zip(sizes[2:], sizes[3:], strict=False)]
    assert max(steps) <= 2 * min(steps), sizes


@pytest.mark.parametrize("step", ["ROUND(CASE WHEN x > 0 THEN {e} ELSE 1.5 END, 1)", "ROUND({e} * 1.5, 1)"],
                         ids=["round-over-case", "round-in-round"])
def test_nested_round_grows_linearly(step):
    # WR-1331: ROUND's overflow check reads a nested value once; it named it three times, so each level tripled
    columns = {"dbo": {"t": {"x": "INT", "d": "DECIMAL(10,2)"}}}
    sql, sizes = "d", []
    for _ in range(6):
        sql = step.format(e=sql)
        sizes.append(len(translate(f"SELECT {sql} FROM dbo.t", columns)[0][0]))
    steps = [b - a for a, b in zip(sizes[1:], sizes[2:], strict=False)]
    assert max(steps) <= 2 * min(steps), sizes


def test_a_nested_round_still_overflows_and_answers(engine):
    assert str(result(engine, "SELECT ROUND(CASE WHEN id > 0 THEN d ELSE 1.5 END, 1) FROM dbo.t WHERE id = 1")
               ["rows"][0][0]) == "12.40"
    with pytest.raises(Exception) as caught:
        result(engine, "SELECT ROUND(CASE WHEN id > 0 THEN CAST(999.95 AS DECIMAL(5,2)) END, 1) FROM dbo.t")
    assert str(caught.value).startswith(_OVERFLOW_8115)


@pytest.mark.parametrize("having, want", [
    ("AVG(d) > 6", [[1]]),  # (12.35 + 0.05) / 2 = 6.200000
    ("AVG(d) = 6.2", [[1]]),
    ("SUM(d) / COUNT(d) > 6.19", [[1]]),
    ("SUM(d) / CAST(2 AS DECIMAL(5,2)) = 6.2", [[1]]),
    ("AVG(w) > 61777", [[1]]),
    ("SUM(w) * SUM(w) > 0", [[1]]),
    ("AVG(d) > 7", []),
])
def test_decimal_division_and_average_run_in_having(engine, having, want):
    # A wide side is bound once through a struct elsewhere; DuckDB's HAVING binder reads its fields as columns
    # ("column b must appear in the GROUP BY clause"), so under HAVING each side is written where it is used.
    sql = f"SELECT 1 AS one FROM dbo.t GROUP BY 1 HAVING {having}"
    assert result(engine, sql)["rows"] == want


@pytest.mark.parametrize("call", ["__kf_decimal_exact('+', '1', '2', 0)", "dbo.__kf_decimal_exact('+', '1', '2', 0)",
                                  '"__kf_decimal_exact"(\'+\', \'1\', \'2\', 0)',
                                  "[__KF_DECIMAL_EXACT]('+', '1', '2', 0)"],
                         ids=["bare", "qualified", "quoted", "bracketed"])
def test_every_spelling_of_an_engine_function_is_refused(call):
    with pytest.raises(ValueError, match="kept for the local engine's own use"):
        translate(f"SELECT {call}", {})


@pytest.mark.parametrize("op", ["*", "/"])
def test_nested_wide_products_in_having_grow_linearly_and_run(engine, op):
    # Under HAVING each wide side is bound by a lambda of its own (no struct): read once, so 10 levels stay small
    columns = {"dbo": {"t": {"id": "INT", "x": "DECIMAL(25,20)"}}}
    sql, sizes = "x", []
    for _ in range(10):
        sql = f"({sql} {op} x)"
        sizes.append(len(translate(f"SELECT id FROM dbo.t GROUP BY id HAVING MAX({sql}) > 0", columns)[0][0]))
    assert sizes[-1] < 50_000, sizes
    steps = [b - a for a, b in zip(sizes[2:], sizes[3:], strict=False)]
    assert max(steps) <= 2 * min(steps), sizes
    rows = result(engine, "SELECT id FROM dbo.t GROUP BY id HAVING MAX((w * w) * w) > 1e15 ORDER BY id")["rows"]
    assert rows == [[1]]  # 123456.0123456789 cubed is about 1.9e15; 99.5 cubed isn't
