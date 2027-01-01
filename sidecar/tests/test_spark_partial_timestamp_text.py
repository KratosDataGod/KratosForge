"""Text Spark reads as a timestamp that DuckDB's cast doesn't (WR-939): a year or a year and month alone
(to_timestamp('2024-02') is 2024-02-01 00:00, CAST('2024' AS TIMESTAMP) 2024-01-01), an hour with no minutes, a
'+' before the year, and spaces around the text. A notebook (Spark SQL, ANSI off) gave NULL for them and Databricks
SQL stopped with DuckDB's own message, also on CAST('2024' AS DATE), which Spark reads as 2024-01-01; Databricks
SQL now stops on a date it can't read with Spark's CAST_INVALID_INPUT. Each case is checked with the session time
zone UTC against Apache Spark 3.5.3 with ANSI off (the notebook) and 4.0.1 with ANSI on (Databricks SQL)."""

import datetime

import pytest

ERROR = "error"
# (query, a notebook's answer, Databricks SQL's answer)
CASES = [
    (
        "SELECT to_timestamp('2024-02')",
        (datetime.datetime(2024, 2, 1, 0, 0),),
        (datetime.datetime(2024, 2, 1, 0, 0),),
    ),
    (
        "SELECT to_timestamp('2024')",
        (datetime.datetime(2024, 1, 1, 0, 0),),
        (datetime.datetime(2024, 1, 1, 0, 0),),
    ),
    (
        "SELECT CAST('2024-02' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 0, 0),),
        (datetime.datetime(2024, 2, 1, 0, 0),),
    ),
    (
        "SELECT CAST('2024' AS TIMESTAMP)",
        (datetime.datetime(2024, 1, 1, 0, 0),),
        (datetime.datetime(2024, 1, 1, 0, 0),),
    ),
    (
        "SELECT CAST('2024' AS DATE)",
        (datetime.date(2024, 1, 1),),
        (datetime.date(2024, 1, 1),),
    ),
    (
        "SELECT CAST('2024-02' AS DATE)",
        (datetime.date(2024, 2, 1),),
        (datetime.date(2024, 2, 1),),
    ),
    (
        "SELECT to_date('2024-02')",
        (datetime.date(2024, 2, 1),),
        (datetime.date(2024, 2, 1),),
    ),
    (
        "SELECT to_date('2024')",
        (datetime.date(2024, 1, 1),),
        (datetime.date(2024, 1, 1),),
    ),
    (
        "SELECT CAST(' 2024-02 ' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 0, 0),),
        (datetime.datetime(2024, 2, 1, 0, 0),),
    ),
    (
        "SELECT CAST('2024-2' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 0, 0),),
        (datetime.datetime(2024, 2, 1, 0, 0),),
    ),
    (
        "SELECT CAST('+2024-02' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 0, 0),),
        (datetime.datetime(2024, 2, 1, 0, 0),),
    ),
    ("SELECT CAST('2024-02T' AS TIMESTAMP)", (None,), ERROR),
    (
        "SELECT CAST('2024-02-3' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 3, 0, 0),),
        (datetime.datetime(2024, 2, 3, 0, 0),),
    ),
    ("SELECT CAST('2024-13' AS TIMESTAMP)", (None,), ERROR),
    ("SELECT CAST('024' AS DATE)", (None,), ERROR),
    (
        "SELECT to_timestamp('2024-02-01 10')",
        (datetime.datetime(2024, 2, 1, 10, 0),),
        (datetime.datetime(2024, 2, 1, 10, 0),),
    ),
    (
        "SELECT CAST('2024-02-01T1' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 1, 0),),
        (datetime.datetime(2024, 2, 1, 1, 0),),
    ),
    (
        "SELECT CAST('2024 ' AS DATE)",
        (datetime.date(2024, 1, 1),),
        (datetime.date(2024, 1, 1),),
    ),
    ("SELECT CAST('2024-02-01T' AS TIMESTAMP)", (None,), ERROR),
    (
        "SELECT CAST('2024-02-01 ' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 0, 0),),
        (datetime.datetime(2024, 2, 1, 0, 0),),
    ),
    (
        "SELECT CAST('2024-02-01 1:2' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 1, 2),),
        (datetime.datetime(2024, 2, 1, 1, 2),),
    ),
    (
        "SELECT CAST('2024-02-01 1:2:3.1234567' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 1, 2, 3, 123456),),
        (datetime.datetime(2024, 2, 1, 1, 2, 3, 123456),),
    ),
    (
        "SELECT CAST('2024-02-01 10:00:00Z' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 10, 0),),
        (datetime.datetime(2024, 2, 1, 10, 0),),
    ),
    ("SELECT CAST('2024-02 10:00' AS TIMESTAMP)", (None,), ERROR),
    ("SELECT CAST('2024 10:00' AS TIMESTAMP)", (None,), ERROR),
    (
        "SELECT CAST('2024-02-01T10:00:00+0100' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 9, 0),),
        (datetime.datetime(2024, 2, 1, 9, 0),),
    ),
    (
        "SELECT CAST('2024-02-01 10:00:00 UTC' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 10, 0),),
        (datetime.datetime(2024, 2, 1, 10, 0),),
    ),
    ("SELECT CAST('20240201' AS TIMESTAMP)", (None,), ERROR),
    ("SELECT CAST('2024-02-30' AS TIMESTAMP)", (None,), ERROR),
    (
        "SELECT CAST('2024-2-1 1' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 1, 0),),
        (datetime.datetime(2024, 2, 1, 1, 0),),
    ),
    (
        "SELECT CAST('2024-02-01 10:00:00.' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 10, 0),),
        (datetime.datetime(2024, 2, 1, 10, 0),),
    ),
    (
        "SELECT CAST('02024-02-01' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 0, 0),),
        (datetime.datetime(2024, 2, 1, 0, 0),),
    ),
    (
        "SELECT CAST('2024-02-01 10:00:00-08' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 18, 0),),
        (datetime.datetime(2024, 2, 1, 18, 0),),
    ),
    (
        "SELECT CAST('2024-02-01T10:00:00.5Z' AS TIMESTAMP)",
        (datetime.datetime(2024, 2, 1, 10, 0, 0, 500000),),
        (datetime.datetime(2024, 2, 1, 10, 0, 0, 500000),),
    ),
    # a column's text is read as the query runs (the cast's SQL), not when it is written
    (
        (
            "SELECT collect_list(CAST(c AS TIMESTAMP)) FROM VALUES ('2024-02'), (' 2024 '), ('2024-02-01 10'), "
            "('+2024-03'), ('2024-02-01T09'), ('nope'), ('2024-02-01 10:30:00') t(c)"
        ),
        (
            [
                datetime.datetime(2024, 2, 1, 0, 0),
                datetime.datetime(2024, 1, 1, 0, 0),
                datetime.datetime(2024, 2, 1, 10, 0),
                datetime.datetime(2024, 3, 1, 0, 0),
                datetime.datetime(2024, 2, 1, 9, 0),
                datetime.datetime(2024, 2, 1, 10, 30),
            ],
        ),
        ERROR,
    ),
    (
        "SELECT collect_list(CAST(c AS DATE)) FROM VALUES ('2024'), ('2024-02 '), ('2024-02-03') t(c)",
        (
            [
                datetime.date(2024, 1, 1),
                datetime.date(2024, 2, 1),
                datetime.date(2024, 2, 3),
            ],
        ),
        (
            [
                datetime.date(2024, 1, 1),
                datetime.date(2024, 2, 1),
                datetime.date(2024, 2, 3),
            ],
        ),
    ),
]


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture(scope="module")
def spark():
    from fabric_desktop.notebook import Kernel

    session = Kernel().namespace["spark"]
    session.conf.set("spark.sql.session.timeZone", "UTC")
    return session


@pytest.fixture(scope="module")
def databricks():
    from fabric_desktop.engines import local_sql
    from fabric_desktop.engines.contract import SessionConfig

    session = local_sql.DuckDBSession(SessionConfig("partial-timestamps"))
    session._con.execute("SET TimeZone = 'UTC'")
    yield session
    session.close()


def _plain(value):
    if isinstance(value, datetime.datetime):
        return value.replace(tzinfo=None)
    return [_plain(v) for v in value] if isinstance(value, list) else value


def _naive(row):
    return tuple(_plain(v) for v in row)


@pytest.mark.parametrize(
    ("query", "want", "_dbx"), CASES, ids=[c[0][7:60] for c in CASES]
)
def test_a_notebook_as_spark(spark, query, want, _dbx):
    assert _naive(spark.sql(query).collect()[0]) == want


@pytest.mark.parametrize(
    ("query", "_nb", "want"), CASES, ids=[c[0][7:60] for c in CASES]
)
def test_databricks_sql_as_spark(databricks, query, _nb, want):
    sql = databricks._sql(query, "databricks")
    if want == ERROR:
        with pytest.raises(Exception):  # noqa: B017, PT011 - Spark stops; the code is pinned below for dates
            databricks._con.sql(sql).fetchall()
        return
    assert _naive(databricks._con.sql(sql).fetchall()[0]) == want


@pytest.mark.parametrize("text", ["024", "2024-13", "x"])
def test_databricks_sql_names_a_date_it_cant_read(databricks, text):
    """Spark's code for a column's text, where DuckDB's cast stopped with its own message."""
    query = (
        f"SELECT CAST(c AS DATE) FROM VALUES ('{text}') t(c)"  # read as the query runs
    )
    with pytest.raises(Exception, match=r"\[CAST_INVALID_INPUT\]"):  # noqa: PT011
        databricks._con.sql(databricks._sql(query, "databricks")).fetchall()


def test_databricks_sql_try_reads_a_date_or_gives_null(databricks):
    """Inside Databricks' try() a date it can't read is NULL rather than CAST_INVALID_INPUT; DuckDB's TRY refused ERROR()."""
    query = "SELECT try(CAST(c AS DATE)) FROM VALUES ('2024-02'), ('x') t(c)"
    rows = databricks._con.sql(databricks._sql(query, "databricks")).fetchall()
    assert rows == [(datetime.date(2024, 2, 1),), (None,)]
