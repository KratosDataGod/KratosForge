"""WR-1114: a ROWS or RANGE frame where T-SQL refuses one (select-over-clause-transact-sql). A ranking function,
NTILE, LAG, LEAD, CUME_DIST and PERCENT_RANK may not have one (Msg 10752), and a frame needs an ORDER BY (Msg 10756).
DuckDB ignored the frame on RANK, and framed the rows in any order without an ORDER BY. Found reviving the lost
WR-736."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    e = local.engine(local.create("Window frames")["id"])
    e.execute("CREATE TABLE dbo.c (id INT)", dialect="tsql")
    e.execute("INSERT INTO dbo.c VALUES (1), (2)", dialect="tsql")
    yield e
    local.close_all()


def rows(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"]


@pytest.mark.parametrize("call, name", [
    ("ROW_NUMBER()", "ROW_NUMBER"), ("RANK()", "RANK"), ("DENSE_RANK()", "DENSE_RANK"), ("NTILE(2)", "NTILE"),
    ("CUME_DIST()", "CUME_DIST"), ("PERCENT_RANK()", "PERCENT_RANK"), ("LAG(id)", "LAG"), ("LEAD(id)", "LEAD"),
])
@pytest.mark.parametrize("frame", ["ROWS UNBOUNDED PRECEDING", "RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW"])
def test_these_may_not_have_a_frame(engine, call, name, frame):
    with pytest.raises(Exception, match=f"Msg 10752, Level 15: The function '{name}' may not have a window frame."):
        rows(engine, f"SELECT {call} OVER (ORDER BY id {frame}) FROM dbo.c")


@pytest.mark.parametrize("frame", ["ROWS UNBOUNDED PRECEDING", "RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW",
                                   "ROWS BETWEEN 1 PRECEDING AND 1 FOLLOWING"])
def test_a_frame_needs_an_order_by(engine, frame):
    with pytest.raises(Exception, match="Msg 10756, Level 15: Window frame with ROWS or RANGE must have an ORDER BY"):
        rows(engine, f"SELECT SUM(id) OVER (PARTITION BY id {frame}) FROM dbo.c")


@pytest.mark.parametrize("sql, expected", [
    ("SELECT SUM(id) OVER (ORDER BY id ROWS UNBOUNDED PRECEDING) FROM dbo.c ORDER BY id", [[1], [3]]),
    ("SELECT FIRST_VALUE(id) OVER (ORDER BY id ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) FROM dbo.c", [[1], [1]]),
    ("SELECT LAST_VALUE(id) OVER (ORDER BY id ROWS BETWEEN CURRENT ROW AND UNBOUNDED FOLLOWING) FROM dbo.c ORDER BY id",
     [[2], [2]]),
    ("SELECT SUM(id) OVER (PARTITION BY id) FROM dbo.c ORDER BY id", [[1], [2]]),
    ("SELECT RANK() OVER (ORDER BY id) FROM dbo.c ORDER BY id", [[1], [2]]),
])
def test_what_t_sql_takes_still_runs(engine, sql, expected):
    assert rows(engine, sql) == expected
