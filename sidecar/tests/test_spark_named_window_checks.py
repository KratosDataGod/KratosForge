"""WR-925: a window named in a WINDOW clause is checked as one written in OVER (...) is.

lag and lead take no frame, they and the ranking functions need an ORDER BY, and a ranking function takes only its
own frame (spark_windows). Those checks read only OVER (...), so the same frame from a WINDOW clause ran: lag(x)
OVER w with w AS (ORDER BY id ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) gave rows where Spark stops. Each case below
was run in Apache Spark 3.5.3 (local mode); here it runs through a notebook's spark.sql and the Databricks SQL cell
path. Found by tests/test_spark_query_corpus.py.
"""

from __future__ import annotations

import pytest
import sqlglot

from fabric_desktop import spark_windows
from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import SessionConfig
from fabric_desktop.notebook import Kernel

T = "VALUES (1, 'a', 10), (2, 'a', 20), (3, 'b', 30) AS t(id, p, x)"
CASES = [  # the query (FROM T), and Spark's rows or the start of this PC's refusal (Spark's own words in it)
    ("lag(x) OVER w AS c FROM {T} WINDOW w AS (ORDER BY id ROWS BETWEEN 1 PRECEDING AND CURRENT ROW)",
     "lag can't be given a window frame"),
    (("lead(x, 1) OVER w AS c FROM {T} WINDOW w AS (PARTITION BY p ORDER BY id ROWS BETWEEN UNBOUNDED PRECEDING AND "
      "UNBOUNDED FOLLOWING)"), "lead can't be given a window frame"),
    ("lag(x) OVER (w) AS c FROM {T} WINDOW w AS (ORDER BY id ROWS BETWEEN 1 PRECEDING AND CURRENT ROW)",
     "lag can't be given a window frame"),
    ("lag(x) OVER w AS c FROM {T} WINDOW w AS (PARTITION BY p)", "lag needs an ORDER BY in its window"),
    ("rank() OVER w AS c FROM {T} WINDOW w AS (ORDER BY x ROWS BETWEEN 1 PRECEDING AND CURRENT ROW)",
     "rank works over ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW only"),
    ("lag(x) OVER w AS c FROM {T} WINDOW w AS (PARTITION BY p ORDER BY id)", [[1, None], [2, 10], [3, None]]),
    ("row_number() OVER w AS c FROM {T} WINDOW w AS (ORDER BY x ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)",
     [[1, 1], [2, 2], [3, 3]]),
    # a frame on another function's window stays: only lag's own window is refused
    (("sum(x) OVER w AS c, lag(x) OVER v AS d FROM {T} WINDOW w AS (ORDER BY id ROWS BETWEEN 1 PRECEDING AND CURRENT "
      "ROW), v AS (ORDER BY id)"), [[1, 10, None], [2, 30, 10], [3, 50, 20]]),
]


@pytest.fixture(scope="module")
def spark():  # noqa: ANN201 - the notebook's spark session
    return Kernel().namespace["spark"]


@pytest.fixture(scope="module")
def session():  # noqa: ANN201
    s = local_sql.DuckDBSession(SessionConfig("named_windows"))
    yield s
    s.close()


def _check(run, query: str, want: object) -> None:  # noqa: ANN001
    sql = "SELECT id, " + query.format(T=T) + " ORDER BY id"
    if isinstance(want, str):
        with pytest.raises(ValueError, match="^" + want) as stop:
            run(sql)
        assert "Spark stops on" in str(stop.value)
    else:
        assert run(sql) == want


@pytest.mark.parametrize("query, want", CASES)
def test_the_notebook_checks_a_named_window(spark, query: str, want: object) -> None:
    _check(lambda q: [list(r) for r in spark.sql(q).collect()], query, want)


@pytest.mark.parametrize("query, want", CASES)
def test_databricks_sql_checks_a_named_window(session, query: str, want: object) -> None:
    _check(lambda q: [list(r) for r in session._con.sql(session._sql(q, "databricks")).fetchall()], query, want)


def test_a_chain_of_named_windows_and_an_unknown_name() -> None:
    """A chain (w3 AS (w2), w2 AS (w1 ...)) is followed to the frame (Spark can't read one; DuckDB can); a name no
    WINDOW clause defines, or a loop of names, is left for DuckDB to stop on."""
    with pytest.raises(ValueError, match="^lag can't be given a window frame"):
        spark_windows.check_windows(sqlglot.parse_one(
            "SELECT lag(x) OVER w3 FROM t WINDOW w1 AS (ORDER BY id), w2 AS (w1 ROWS BETWEEN 1 PRECEDING AND CURRENT "
            "ROW), w3 AS (w2)", read="spark"))
    unknown = sqlglot.parse_one("SELECT lag(x) OVER nowhere FROM t", read="spark")
    assert spark_windows.check_windows(unknown) is unknown
    looped = sqlglot.parse_one("SELECT lag(x) OVER a FROM t WINDOW a AS (b), b AS (a ORDER BY id)", read="spark")
    assert spark_windows.check_windows(looped) is looped
