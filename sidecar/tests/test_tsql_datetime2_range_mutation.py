"""Mutation testing batch 805: tsql_types._microseconds (WR-799) drops only a datetime2(7)'s or datetimeoffset(7)'s 7.

Any other type written with a 7 keeps it: decimal(7) is decimal(7,0) in T-SQL (decimal and numeric, Microsoft
Learn: "s ... defaults to 0"), so 1.5 rounds to 2."""

from __future__ import annotations

import pytest

from fabric_desktop.localdata import LocalData


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("dt2_mut") / "app" / "local-data")
    yield local.engine(local.create("datetime2 range")["id"])
    local.close_all()


@pytest.mark.parametrize(("sql", "want"), [("SELECT CAST(1.5 AS DECIMAL(7)) AS v", "2"),
                                           ("SELECT CAST(12.345 AS NUMERIC(7)) AS v", "12")])
def test_a_decimal_written_with_7_keeps_its_size(engine, sql, want):
    assert engine.execute(sql, dialect="tsql")["rows"] == [[want]]
