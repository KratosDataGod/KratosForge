"""WR-1116 (fuzz round 8, R8-T3): CONVERT styles 10, 11 and 12, and T-SQL's two-digit year cutoff.

functions/cast-and-convert-transact-sql: style 10 is mm-dd-yy, 11 is yy/mm/dd and 12 is yymmdd. sqlglot keeps those
three as T-SQL's letters, so a date written with them came out as the letters ("mm-dd-yy") and text read with them
didn't parse. The configure-the-two-digit-year-cutoff page: a two-digit year is read with the cutoff 2049, so 00 to
49 are 2000 to 2049 and 50 to 99 are 1950 to 1999; DuckDB's %y made 50 to 68 the 2050s and 2060s.
"""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata.tsql import translate


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("wr1116") / "app" / "local-data")
    e = local.engine(local.create("Styles")["id"])
    e.execute("CREATE TABLE dbo.t (s VARCHAR(20), d DATE)")
    e.execute("INSERT INTO dbo.t VALUES ('12/30/55', '2024-12-30'), ('12/30/49', '1999-01-02'), (NULL, NULL)")
    yield e
    local.close_all()


def one(engine, sql):
    [[value]] = [list(r) for r in engine.execute(sql, dialect="tsql")["rows"]]
    return str(value) if value is not None else None


@pytest.mark.parametrize("style, want", [(10, "12-30-24"), (11, "24/12/30"), (12, "241230")])
@pytest.mark.parametrize("value", ["CAST('2024-12-30' AS DATE)", "CAST('2024-12-30 16:05:07.003' AS DATETIME)",
                                   "CAST('2024-12-30 16:05:07' AS DATETIME2(3))"])
def test_styles_10_11_and_12_write_the_date(engine, value, style, want):
    assert one(engine, f"SELECT CONVERT(VARCHAR(40), {value}, {style})") == want


@pytest.mark.parametrize("text, style", [("12-30-24", 10), ("24/12/30", 11), ("241230", 12)])
def test_styles_10_11_and_12_read_the_date(engine, text, style):
    assert one(engine, f"SELECT CONVERT(DATE, '{text}', {style})") == "2024-12-30"


@pytest.mark.parametrize("text, style, want", [
    ("12/30/49", 1, "2049-12-30"), ("12/30/50", 1, "1950-12-30"), ("12/30/55", 1, "1955-12-30"),
    ("12/30/68", 1, "1968-12-30"), ("12/30/00", 1, "2000-12-30"), ("55.12.30", 2, "1955-12-30"),
    ("30/12/60", 3, "1960-12-30"), ("30.12.60", 4, "1960-12-30"), ("30-12-60", 5, "1960-12-30"),
    ("30 Dec 60", 6, "1960-12-30"), ("12-30-50", 10, "1950-12-30"), ("501230", 12, "1950-12-30"),
])
def test_a_two_digit_year_is_read_with_the_2049_cutoff(engine, text, style, want):
    assert one(engine, f"SELECT CONVERT(DATE, '{text}', {style})") == want


def test_a_four_digit_year_is_left_as_written(engine):
    assert one(engine, "SELECT CONVERT(DATE, '12/30/2055', 101)") == "2055-12-30"


def test_a_datetime_keeps_its_time_past_the_cutoff(engine):
    assert one(engine, "SELECT CONVERT(DATETIME, '12-30-60', 10)").startswith("1960-12-30 00:00:00")


def test_try_convert_of_a_date_that_doesnt_exist_is_null(engine):
    assert one(engine, "SELECT TRY_CONVERT(DATE, '13-30-24', 10)") is None


def test_a_column_is_read_once_and_nulls_stay_null(engine):
    rows = engine.execute("SELECT CONVERT(DATE, s, 1) FROM dbo.t", dialect="tsql")["rows"]
    assert [str(r[0]) if r[0] is not None else None for r in rows] == ["1955-12-30", "2049-12-30", None]
    [sql] = translate("SELECT CONVERT(DATE, s, 1) FROM dbo.t", {"dbo": {"t": {"s": "VARCHAR(20)"}}})[0]
    assert sql.count("STRPTIME(") == 1


def test_a_date_column_written_with_style_12(engine):
    rows = engine.execute("SELECT CONVERT(VARCHAR(6), d, 12) FROM dbo.t", dialect="tsql")["rows"]
    assert [r[0] for r in rows] == ["241230", "990102", None]


# ---- re-fuzz of round 8: a styled CONVERT inside another one, style 13 read, and text converted to text

DT = "CAST('2024-12-30 16:05:07.003' AS DATETIME)"


@pytest.mark.parametrize("outer", [13, 113])
def test_a_styled_convert_inside_another_keeps_its_own_style(engine, outer):
    out = one(engine, f"SELECT CONVERT(DATETIME, CONVERT(VARCHAR(40), {DT}, 13), {outer})")
    assert out.startswith("2024-12-30 16:05:07.003")  # the seconds were lost: the inner one wrote "ss"


@pytest.mark.parametrize("style", [10, 11, 12])
def test_a_date_written_and_read_back_with_the_same_style(engine, style):
    rows = engine.execute(f"SELECT CONVERT(DATE, CONVERT(VARCHAR(30), d, {style}), {style}) FROM dbo.t "
                          "WHERE d IS NOT NULL", dialect="tsql")["rows"]
    assert [str(r[0]) for r in rows] == ["2024-12-30", "1999-01-02"]


def test_three_converts_deep(engine):
    sql = f"SELECT CONVERT(VARCHAR(40), CONVERT(DATETIME, CONVERT(VARCHAR(40), {DT}, 9), 9), 9)"
    assert one(engine, sql) == "Dec 30 2024  4:05:07:003PM"


@pytest.mark.parametrize("style", [13, 113])
def test_style_13_reads_its_seconds(engine, style):
    out = one(engine, f"SELECT CONVERT(DATETIME, '26 Dec 1964 18:11:43:860', {style})")
    assert out.startswith("1964-12-26 18:11:43.86")


@pytest.mark.parametrize("sql", ["SELECT CONVERT(VARCHAR(30), s, 0) FROM dbo.t WHERE s = '12/30/55'",
                                 "SELECT CONVERT(VARCHAR(30), '12/30/55', 101)"])
def test_text_converted_to_text_ignores_the_style(engine, sql):
    assert one(engine, sql) == "12/30/55"
