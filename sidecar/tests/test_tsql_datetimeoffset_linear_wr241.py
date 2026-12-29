"""WR-241, Security's review: a chain of datetimeoffset functions translates in time that grows linearly with its
depth, and a long datetimeoffset text is refused at once. AT TIME ZONE's offset is worked out from its UTC time, so
the time is bound once (tsql._once) before its offset or local time is read."""
from __future__ import annotations

import time

import pytest

from fabric_desktop.localdata import LocalData
from tests.cpu_time import gc_paused

CET = "Central European Standard Time"


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    local = LocalData(tmp_path_factory.mktemp("offsets-linear") / "app" / "local-data")
    return local.engine(local.create("Offsets linear")["id"])


def _took(engine, sql):
    with gc_paused():  # tests/cpu_time.py: a collection isn't this work's time
        start = time.thread_time()
        rows = engine.execute(sql, dialect="tsql")["rows"]
        return time.thread_time() - start, rows


@pytest.mark.parametrize("wrap", [
    lambda v: f"TODATETIMEOFFSET(({v} AT TIME ZONE '{CET}'), '+01:00')",  # the shape that grew 3 times a level
    lambda v: f"({v} AT TIME ZONE '{CET}')",
    lambda v: f"SWITCHOFFSET(({v} AT TIME ZONE '{CET}'), '-05:00')",
])
def test_a_deep_alternating_chain_stays_linear(engine, wrap):
    def sql(depth):
        value = "CAST('2024-03-06 10:00' AS DATETIME2)"
        for _ in range(depth):
            value = wrap(value)
        return f"SELECT CAST({value} AS VARCHAR(34))"
    def best(depth):  # the least of three runs, so a pause on a busy runner isn't read as growth
        runs = [_took(engine, sql(depth)) for _ in range(3)]
        return min(took for took, _ in runs), runs[0][1]
    _took(engine, sql(1))
    small, rows = best(3)
    large, deep_rows = best(12)
    assert deep_rows == rows and deep_rows[0][0].startswith("2024-03-06 ")
    # 4 times as deep: a linear chain takes about 4 times as long; the exponential one took over 100 s at depth 12
    assert large < max(small, 0.1) * 16


def test_a_long_datetimeoffset_text_is_refused_at_once(engine):
    with gc_paused():  # tests/cpu_time.py: a collection isn't this work's time
        start = time.thread_time()
        with pytest.raises(Exception, match="isn't read as a datetimeoffset here"):
            engine.execute("SELECT CAST('2024-01-01" + " " * 40000 + "x' AS DATETIMEOFFSET)", dialect="tsql")
        assert time.thread_time() - start < 1
