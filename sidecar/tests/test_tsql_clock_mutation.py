"""Mutation testing batch 803: the clock functions (WR-744) read inside another function.

GETDATE() and SYSDATETIME() are written out with their own alias only where they are a SELECT's own value; inside
COALESCE or ISNULL the alias would break the statement. The clock's value changes, so these read the type."""

from __future__ import annotations

import datetime

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("clock_mut") / "app" / "local-data")
    yield local.engine(local.create("Clock")["id"])
    local.close_all()


@pytest.mark.parametrize("sql", ["SELECT CAST(COALESCE(NULL, GETDATE()) AS DATE) AS d",
                                 "SELECT YEAR(COALESCE(NULL, SYSDATETIME())) AS d",
                                 "SELECT ISNULL(NULL, GETUTCDATE()) AS d"])
def test_clock_inside_another_function_runs(engine, sql):
    result = engine.execute(sql, dialect="tsql")
    assert [c["name"] for c in result["columns"]] == ["d"]
    value = result["rows"][0][0]
    assert value is not None
    if "YEAR" in sql:
        assert value >= 2024
    else:
        datetime.date.fromisoformat(str(value)[:10])

