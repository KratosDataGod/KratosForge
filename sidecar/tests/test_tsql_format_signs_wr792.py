"""WR-792: FORMAT's 'P', a negative 'C', and a negative number that rounds to zero, as Fabric Warehouse writes them.

Fabric's own answers (checked by the coordinator 12-07): FORMAT(0.1234, 'P') is 12.34%, FORMAT(-1234.5, 'C') is
($1,234.50), and FORMAT(-0.001, '0.00') and FORMAT(-0.001, 'N2') are 0.00. A negative 'P', 'C' or 'P' outside
en-US, and a two-section custom format's negative zero stay refused by name.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("signs") / "app" / "local-data")
    return local.engine(local.create("Signs")["id"])


def one(engine, sql):
    return engine.execute(f"SELECT {sql} AS v", dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("sql, want", [
    ("FORMAT(0.1234, 'P')", "12.34%"),
    ("FORMAT(0.1234, 'p')", "12.34%"),
    ("FORMAT(0.1234, 'P0')", "12%"),
    ("FORMAT(0.12345, 'P2')", "12.35%"),  # half away from zero
    ("FORMAT(0.5, 'P1')", "50.0%"),
    ("FORMAT(12.5, 'P')", "1,250.00%"),
    ("FORMAT(0, 'P')", "0.00%"),
    ("FORMAT(1, 'P')", "100.00%"),
    ("FORMAT(30000000, 'P0')", "3,000,000,000%"),  # an int's percent is multiplied wide
    ("FORMAT(CAST(NULL AS DECIMAL(5, 2)), 'P')", None),
    ("FORMAT(0.1234, 'P', 'en-US')", "12.34%"),
])
def test_percent(engine, sql, want):
    assert one(engine, sql) == want


@pytest.mark.parametrize("sql, want", [
    ("FORMAT(-1234.5, 'C')", "($1,234.50)"),
    ("FORMAT(-1234.5, 'C0')", "($1,235)"),
    ("FORMAT(-1234.5, 'C3')", "($1,234.500)"),
    ("FORMAT(-5, 'C')", "($5.00)"),
    ("FORMAT(-0.001, 'C')", "$0.00"),  # rounds to zero: no parentheses (inferred from the live 0.00 rule, not seen live yet)
    ("FORMAT(1234.5, 'C')", "$1,234.50"),
    ("FORMAT(0, 'C')", "$0.00"),
])
def test_currency_below_zero_is_in_parentheses(engine, sql, want):
    assert one(engine, sql) == want


@pytest.mark.parametrize("sql, want", [
    ("FORMAT(-0.001, '0.00')", "0.00"),
    ("FORMAT(-0.001, 'N2')", "0.00"),
    ("FORMAT(-0.004, 'F2')", "0.00"),
    ("FORMAT(-0.4, 'N0')", "0"),
    ("FORMAT(-0.001, 'N2', 'de-DE')", "0,00"),
    ("FORMAT(-0.001, '#,##0.0')", "0.0"),
    ("FORMAT(-0.0001, '0.0%')", "0.0%"),  # inferred from the live 0.00 rule, not seen live yet
    ("FORMAT(-0.005, 'N2')", "-0.01"),  # rounds away from zero: keeps its sign
    ("FORMAT(-1.5, 'N2')", "-1.50"),
])
def test_a_negative_number_that_rounds_to_zero_has_no_sign(engine, sql, want):
    assert one(engine, sql) == want


def test_a_column_of_signs(engine):
    r = engine.execute("SELECT FORMAT(CAST(x AS DECIMAL(5, 2)), 'C') AS c, FORMAT(CAST(x AS DECIMAL(5, 2)), 'N1') AS n FROM (VALUES (1, -2.5), (2, -0.01), "
                       "(3, 0.25), (4, NULL)) v(id, x) ORDER BY id", dialect="tsql")
    assert r["rows"] == [["($2.50)", "-2.5"], ["($0.01)", "0.0"], ["$0.25", "0.3"],
                         [None, None]]


@pytest.mark.parametrize("sql, says", [
    ("FORMAT(-0.1234, 'P')", "'P' of a negative number"),
    ("FORMAT(0.1234, 'P', 'de-DE')", "'P' (percent) outside 'en-US'"),
    ("FORMAT(1234.5, 'C', 'en-GB')", "'C' (currency) outside 'en-US'"),
    ("FORMAT(-0.001, '0.00;(0.00)')", "rounds to zero"),
    ("FORMAT(0.1, 'P123')", "at most two digits"),
])
def test_what_stays_refused(engine, sql, says):
    with pytest.raises(Exception) as caught:
        engine.execute(f"SELECT {sql} AS v", dialect="tsql")
    assert "on the local engine" in str(caught.value)
    assert says in str(caught.value), str(caught.value)
