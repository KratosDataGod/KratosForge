"""WR-798: DATEADD of a datetime2(7) value. A datetime2(7) is a TIMESTAMP_NS in DuckDB, and DuckDB 2.0.1 can't
compare one with the DATE bounds of the WR-719 overflow check, so DATEADD(ms, 1, CAST('2024-01-01' AS datetime2(7)))
stopped with a conversion error instead of giving 2024-01-01 00:00:00.001. The check now reads the value as a
TIMESTAMP, which compares on DuckDB 1.5.6, 2.0.0 and 2.0.1.

The overflow case uses datetime2(3): a datetime2(7) value can't reach 9999, because DuckDB's TIMESTAMP_NS stops at
2262-04-11, a limit this change leaves as it was."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("app") / "local-data")
    yield local.engine(local.create("DATEADD datetime2(7)")["id"])
    local.close_all()


def one(engine, sql):
    return engine.execute(sql, dialect="tsql")["rows"][0][0]


@pytest.mark.parametrize("sql", [
    "SELECT DATEADD(ms, 1, CAST('2024-01-01' AS datetime2(7)))",
    "SELECT DATEADD(ms, 1, DATETIME2FROMPARTS(2024, 1, 1, 0, 0, 0, 0, 7))",
])
def test_dateadd_of_a_datetime2_7_adds(engine, sql):
    assert one(engine, sql) == "2024-01-01 00:00:00.001000"


def test_dateadd_of_a_datetime2_7_in_a_where(engine):
    sql = "SELECT 1 WHERE DATEADD(day, 1, CAST('2024-01-01' AS datetime2(7))) > CAST('2024-01-01' AS datetime2(7))"
    assert one(engine, sql) == 1


def test_dateadd_past_9999_still_stops_with_517(engine):
    for kind in ("datetime2(3)", "date"):
        with pytest.raises(Exception, match="caused an overflow"):
            engine.execute(f"SELECT DATEADD(year, 1, CAST('9999-06-01' AS {kind}))", dialect="tsql")
