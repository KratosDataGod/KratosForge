"""WR-924: first, last, first_value and last_value with IGNORE NULLS (or ignoreNulls true) keep their value as written.

The IGNORE NULLS rewrite used to write the value as DuckDB text and read it back, so d / 3 came back as
d / NULLIF(3, 0): typed as a division by an int column, decimal(21,13), where Spark types the literal 3 as
decimal(1,0) and the division decimal(14,6); and with ANSI on (the Databricks SQL path) d / 0 gave NULL where Spark
stops with DIVIDE_BY_ZERO. Each expected answer below was run in Apache Spark 3.5.3 (local mode, UTC), ANSI off for
the notebook's spark.sql and on for the Databricks SQL cell path. Found by tests/test_spark_query_corpus.py.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import SessionConfig
from fabric_desktop.notebook import Kernel

T = "VALUES (1, CAST(1.25 AS DECIMAL(10,2))), (2, NULL), (3, CAST(-0.50 AS DECIMAL(10,2))) AS t(id, d)"
THIRD, LESS = Decimal("0.416667"), Decimal("-0.166667")
CASES = [
    ("first_value(d / 3) IGNORE NULLS OVER (ORDER BY id DESC)", [LESS, LESS, LESS]),
    ("last_value(d / 3, true) OVER (ORDER BY id)", [THIRD, THIRD, LESS]),
    ("first(d / 3, true)", [THIRD]),
    ("last(d / 3) IGNORE NULLS", [LESS]),
]


@pytest.fixture(scope="module")
def spark():  # noqa: ANN201 - the notebook's spark session
    return Kernel().namespace["spark"]


@pytest.fixture(scope="module")
def session():  # noqa: ANN201
    s = local_sql.DuckDBSession(SessionConfig("ignore_nulls"))
    yield s
    s.close()


def _query(value: str) -> str:
    return f"SELECT {value} AS c FROM {T}" + (" ORDER BY id" if " OVER " in value else "")


@pytest.mark.parametrize("value, want", CASES)
def test_the_notebook_gives_sparks_decimal_type(spark, value: str, want: list[Decimal]) -> None:
    df = spark.sql(_query(value))
    assert df.dtypes == [("c", "decimal(14,6)")]
    assert [r[0] for r in df.collect()] == want


@pytest.mark.parametrize("value", ["first_value(d / 0) IGNORE NULLS OVER (ORDER BY id)", "last(d / 0, true)"])
def test_the_notebook_divides_by_zero_as_null(spark, value: str) -> None:
    df = spark.sql(_query(value))
    assert df.dtypes == [("c", "decimal(14,6)")]
    assert {r[0] for r in df.collect()} == {None}


@pytest.mark.parametrize("value, want", CASES)
def test_databricks_sql_gives_sparks_decimal_type(session, value: str, want: list[Decimal]) -> None:
    result = session._con.sql(session._sql(_query(value), "databricks"))
    assert [str(t) for t in result.types] == ["DECIMAL(14,6)"]
    assert [r[0] for r in result.fetchall()] == want


@pytest.mark.parametrize("value", ["first_value(d / 0) IGNORE NULLS OVER (ORDER BY id)", "last(d / 0, true)"])
def test_databricks_sql_stops_on_a_division_by_zero(session, value: str) -> None:
    with pytest.raises(Exception, match=r"\[DIVIDE_BY_ZERO\]"):
        session._con.sql(session._sql(_query(value), "databricks")).fetchall()


def test_a_column_named_like_the_rewrite_s_placeholder_keeps_its_place(spark) -> None:
    """The rewrite's placeholder for the value is replaced only inside the function, not in the window's own
    PARTITION BY or ORDER BY, where a column of that name is the user's (Security, WR-924)."""
    rows = spark.sql("SELECT id, first_value(d) IGNORE NULLS OVER (PARTITION BY __fd_ignored_value__ ORDER BY id) AS c "
                     "FROM VALUES (1, 'a', 1), (2, 'b', 2), (3, 'a', NULL) AS t(id, __fd_ignored_value__, d) "
                     "ORDER BY id").collect()
    assert [list(r) for r in rows] == [[1, 1], [2, 2], [3, 1]]
