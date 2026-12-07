"""WR-743: DATE_BUCKET on the local engine gives Microsoft Learn's documented answers, or is refused by name where
Learn's page doesn't settle it. No Fabric Warehouse was called."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData
from fabric_desktop.localdata.tsql import translate

_D = "CAST('2020-04-15 21:22:11' AS DATETIME2)"
_E = "CAST('2020-04-30 21:21:21' AS DATETIME2)"


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("bucket") / "app" / "local-data")
    e = local.engine(local.create("Bucket")["id"])
    e.execute("CREATE TABLE dbo.ships AS SELECT * FROM (VALUES (1, TIMESTAMP '2011-01-03 08:00:00', 5), "
              "(2, TIMESTAMP '2011-01-09 23:00:00', 7), (3, TIMESTAMP '2011-01-10 00:00:00', 2)) v(id, shipped, qty)")
    e.execute("CREATE TABLE dbo.days AS SELECT DATE '2020-04-15' AS day, TIME '10:00:00' AS t")
    yield e
    local.close_all()


def first(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


def text(expr: str) -> str:
    return f"SELECT CONVERT(varchar(30), {expr}, 121)"


# (case, T-SQL, T-SQL's first cell). tests/tsql_coverage.py counts these as value checks.
GAPS = [
    ("DATE_BUCKET week 1 (Learn)", text(f"DATE_BUCKET(WEEK, 1, {_D})"), "2020-04-13 00:00:00.0000000"),
    ("DATE_BUCKET week 2 (Learn)", text(f"DATE_BUCKET(WEEK, 2, {_D})"), "2020-04-13 00:00:00.0000000"),
    ("DATE_BUCKET week 3 (Learn)", text(f"DATE_BUCKET(WEEK, 3, {_D})"), "2020-04-13 00:00:00.0000000"),
    ("DATE_BUCKET week 6 (Learn)", text(f"DATE_BUCKET(WEEK, 6, {_D})"), "2020-04-13 00:00:00.0000000"),
    ("DATE_BUCKET week 5 (Learn)", text(f"DATE_BUCKET(WEEK, 5, {_D})"), "2020-04-06 00:00:00.0000000"),
    ("DATE_BUCKET week 5 from an origin (Learn)",
     text("DATE_BUCKET(WEEK, 5, CAST('2020-06-15 21:22:11' AS DATETIME2), CAST('2019-01-01 00:00:00' AS DATETIME2))"),
     "2020-06-09 00:00:00.0000000"),
    ("DATE_BUCKET wk abbreviation (Learn A)", text(f"DATE_BUCKET(wk, 1, {_E})"), "2020-04-27 00:00:00.0000000"),
    ("DATE_BUCKET day (Learn A)", text(f"DATE_BUCKET(DAY, 1, {_E})"), "2020-04-30 00:00:00.0000000"),
    ("DATE_BUCKET hour (Learn A)", text(f"DATE_BUCKET(HOUR, 1, {_E})"), "2020-04-30 21:00:00.0000000"),
    ("DATE_BUCKET minute (Learn A)", text(f"DATE_BUCKET(MINUTE, 1, {_E})"), "2020-04-30 21:21:00.0000000"),
    ("DATE_BUCKET second (Learn A)", text(f"DATE_BUCKET(SECOND, 1, {_E})"), "2020-04-30 21:21:21.0000000"),
    ("DATE_BUCKET 365 days (Learn B)",
     text("DATE_BUCKET(DAY, 365, CAST('2000-01-01 01:01:01.1110000' AS DATETIME2))"), "1999-12-08 00:00:00.0000000"),
    ("DATE_BUCKET dayofyear is day (Learn)", text(f"DATE_BUCKET(dayofyear, 1, {_E})"), "2020-04-30 00:00:00.0000000"),
    ("DATE_BUCKET quarter of a date", "SELECT DATE_BUCKET(QUARTER, 1, CAST('2020-05-15' AS DATE))", "2020-04-01"),
    ("DATE_BUCKET year of a date", "SELECT DATE_BUCKET(YEAR, 1, CAST('2020-05-15' AS DATE))", "2020-01-01"),
    ("DATE_BUCKET NULL date", "SELECT DATE_BUCKET(DAY, 1, CAST(NULL AS DATE))", None),
    ("DATE_BUCKET NULL number", "SELECT DATE_BUCKET(DAY, NULL, CAST('2020-05-15' AS DATE))", None),
]


@pytest.mark.parametrize("sql, want", [(s, w) for _, s, w in GAPS], ids=[c for c, _, _ in GAPS])
def test_tsqls_documented_answer(engine, sql, want):
    got = first(engine, sql)
    assert (str(got) if got is not None else None) == want


def test_weekly_buckets_of_a_column_group_rows(engine):
    rows = engine.execute("SELECT DATE_BUCKET(WEEK, 1, shipped) AS wk, SUM(qty) FROM dbo.ships "
                          "GROUP BY DATE_BUCKET(WEEK, 1, shipped) ORDER BY wk", dialect="tsql")["rows"]
    assert [[str(w)[:10], q] for w, q in rows] == [["2011-01-03", 12], ["2011-01-10", 2]]


def test_the_result_keeps_the_dates_type(engine):
    assert first(engine, "SELECT CONVERT(varchar(30), DATE_BUCKET(DAY, 1, CAST('2020-05-15 10:00' AS DATETIME)))") \
        == "May 15 2020 12:00AM"
    assert first(engine, text("DATE_BUCKET(HOUR, 1, CAST('2020-05-15 10:30' AS DATETIME2(3)))")) \
        == "2020-05-15 10:00:00.000"


@pytest.mark.parametrize("sql", ["SELECT DATE_BUCKET(DAY, -1, CAST('2020-05-15' AS DATE))",
                                 "SELECT DATE_BUCKET(DAY, 0, CAST('2020-05-15' AS DATE))"])
def test_a_width_below_1_is_tsqls_error_9834(engine, sql):
    with pytest.raises(Exception, match="Invalid bucket width value passed to DATE_BUCKET function"):
        engine.execute(sql, dialect="tsql")


def test_a_width_from_a_column_is_checked_row_by_row(engine):
    with pytest.raises(Exception, match="Invalid bucket width value"):
        engine.execute("SELECT DATE_BUCKET(DAY, id - 1, shipped) FROM dbo.ships", dialect="tsql")


@pytest.mark.parametrize("sql, words", [
    ("SELECT DATE_BUCKET(DAY, 1, '2020-05-15')", "not text, for its date"),
    ("SELECT DATE_BUCKET(FOO, 1, CAST('2020-05-15' AS DATE))", "doesn't take 'FOO' as its datepart"),
    ("SELECT DATE_BUCKET(DAY, 1)", "requires 3 to 4 arguments"),
    ("SELECT DATE_BUCKET(DAY, 1, CAST('2020-05-15' AS DATE), CAST('2020-01-01' AS DATETIME2))", "of one type"),
])
def test_what_tsql_stops_on_stops_here(engine, sql, words):
    with pytest.raises(ValueError, match=words):
        engine.execute(sql, dialect="tsql")


@pytest.mark.parametrize("sql, words", [
    ("SELECT DATE_BUCKET(DAY, 1, CAST('1800-05-15' AS DATETIME2))", "DATE_BUCKET of a date before its origin"),
    ("SELECT DATE_BUCKET(MONTH, 1, CAST('2020-05-15' AS DATETIME2), CAST('2020-01-15' AS DATETIME2))",
     "from an origin that isn't the first of a month"),
    ("SELECT DATE_BUCKET(HOUR, 1, CAST('2020-05-15' AS DATE))", "DATE_BUCKET by hour of a date value"),
    ("SELECT DATE_BUCKET(MINUTE, 1, CAST('10:00' AS TIME))", "DATE_BUCKET of a time or datetimeoffset"),
    ("SELECT DATE_BUCKET(DAY, 1, CAST('2020-05-15' AS DATETIME2), '2020-01-01')", "origin written as text"),
])
def test_what_learn_doesnt_settle_is_refused_by_name(engine, sql, words):
    with pytest.raises(Exception, match=f"on the local engine: .*{words}"):
        engine.execute(sql, dialect="tsql")


def test_each_argument_is_read_once_so_nesting_stays_linear():
    sizes, inner = [], "CAST('2020-05-15' AS DATETIME2)"
    for _ in range(5):
        inner = f"DATE_BUCKET(DAY, 1, {inner}, CAST('1900-01-01' AS DATETIME2))"
        sizes.append(len(translate(f"SELECT {inner}", {})[0][0]))
    steps = [b - a for a, b in zip(sizes, sizes[1:], strict=False)]
    assert max(steps) - min(steps) <= 10, sizes


def test_a_column_named_like_its_lambda_is_refused_by_name():
    with pytest.raises(ValueError, match="on the local engine: a column named __kf_bucket"):
        translate("SELECT DATE_BUCKET(DAY, 1, __kf_bucket) FROM dbo.t", {})


def test_an_unread_tables_lambda_named_column_doesnt_stop_the_query():
    columns = {"dbo": {"other": {"__kf_bucket": "INTEGER"}, "t": {"d": "TIMESTAMP"}}}
    translate("SELECT DATE_BUCKET(DAY, 1, d) FROM dbo.t", columns)
    with pytest.raises(ValueError, match="a column named __kf_bucket"):
        translate("SELECT DATE_BUCKET(DAY, 1, d) FROM dbo.t JOIN other ON 1 = 1", columns)


@pytest.mark.parametrize("sql, want", [
    ("SELECT CONVERT(varchar(30), DATE_BUCKET(WEEK, 1, day), 121) FROM dbo.days", "2020-04-13"),
    ("SELECT CONVERT(varchar(30), DATE_BUCKET(MONTH, 1, day), 121) FROM dbo.days", "2020-04-01"),
    ("SELECT CONVERT(varchar(30), DATE_BUCKET(WEEK, 1, d.day), 121) FROM dbo.days d", "2020-04-13"),
])
def test_a_date_columns_bucket_is_a_date(engine, sql, want):
    assert first(engine, sql) == want


def test_a_date_columns_value_is_a_date(engine):
    assert first(engine, "SELECT DATE_BUCKET(WEEK, 1, day) FROM dbo.days") == "2020-04-13"  # no time: a date


@pytest.mark.parametrize("sql, words", [
    ("SELECT DATE_BUCKET(HOUR, 1, day) FROM dbo.days", "DATE_BUCKET by hour of a date value"),
    ("SELECT DATE_BUCKET(MINUTE, 5, day) FROM dbo.days", "DATE_BUCKET by minute of a date value"),
    ("SELECT DATE_BUCKET(MINUTE, 5, t) FROM dbo.days", "DATE_BUCKET of a time or datetimeoffset"),
    ("SELECT DATE_BUCKET(DAY, 1, DATEADD(day, 1, day)) FROM dbo.days", "whose type the query doesn't show"),
])
def test_a_date_or_time_column_is_refused_as_its_type_says(engine, sql, words):
    with pytest.raises(Exception, match=f"on the local engine: .*{words}"):
        engine.execute(sql, dialect="tsql")


def test_a_timestamp_column_and_an_untyped_timestamp_still_run(engine):
    assert first(engine, text("DATE_BUCKET(WEEK, 1, shipped)") + " FROM dbo.ships WHERE id = 2") == \
        "2011-01-03 00:00:00.000000"
    assert first(engine, "SELECT CAST(DATE_BUCKET(DAY, 1, DATEADD(hour, 1, shipped)) AS DATE) FROM dbo.ships "
                 "WHERE id = 1") == "2011-01-03"


def test_a_name_the_query_defines_again_is_checked_when_it_runs(engine):
    # The CTE's day is a timestamp named like the table's date column: its type is read when the query runs
    sql = ("WITH c AS (SELECT CAST(day AS DATETIME2) AS day FROM dbo.days) "
           "SELECT CONVERT(varchar(30), DATE_BUCKET(WEEK, 1, day), 121) FROM c")
    assert first(engine, sql).startswith("2020-04-13 00:00:00")
    with pytest.raises(Exception, match="whose type the query doesn't show"):
        engine.execute("WITH c AS (SELECT CAST(shipped AS DATE) AS shipped FROM dbo.ships) "
                       "SELECT DATE_BUCKET(DAY, 1, shipped) FROM c", dialect="tsql")


def test_an_output_named_like_its_date_column_stays_a_date(engine):
    assert first(engine, "SELECT DATE_BUCKET(WEEK, 1, day) AS day FROM dbo.days") == "2020-04-13"
