"""Forge Blocks modeling batch: behavior the data-driven block tests can't reach, such as Python's own time zone."""

from __future__ import annotations

import datetime as dt
import importlib.util
import time

import pytest

from fabric_desktop import forge_blocks as fb
from fabric_desktop.forge_blocks import verify


def _apache_spark() -> bool:
    if importlib.util.find_spec("pyspark") is None:
        return False
    try:
        verify.engine("pyspark")
    except verify.Unavailable:
        return False
    return True


@pytest.fixture
def chicago_python():
    """Python's local zone is Chicago while the Spark session stays on UTC.

    Windows has no time.tzset, so there the test runs in the machine's own zone instead.
    """
    if not hasattr(time, "tzset"):
        yield
        return
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("TZ", "America/Chicago")
        time.tzset()
        yield
    time.tzset()  # back to the process's own TZ, set or not


def test_scd2_on_spark_keeps_the_wall_time_whatever_pythons_zone(chicago_python):
    """A plain datetime literal went through Python's local zone, so TIMESTAMP_NTZ versions opened and
    closed six hours late in Chicago with the session on UTC."""
    if not _apache_spark():
        pytest.skip("Apache Spark isn't installed here")
    eng = verify.engine("pyspark")
    ns = eng.namespace()
    ns["inc"] = eng.frame({"columns": {"id": "string", "city": "string"}, "rows": [["C1", "Oslo"]]})
    ns["dim"] = eng.frame({"columns": {"id": "string", "city": "string", "valid_from": "timestamp", "valid_to": "timestamp",
                                       "is_current": "bool"}, "rows": [["C1", "Bergen", "2026-01-01T00:00:00", None, True]]})
    config = {"incoming": "inc", "current": "dim", "keys": ["id"], "tracked": ["city"], "effective_at": "2026-06-01T08:30:00"}
    exec(fb.generate("modeling.scd2_changes", config, "pyspark")["code"], ns)  # noqa: S102 - our own generated code
    moment = dt.datetime(2026, 6, 1, 8, 30)
    assert [r["valid_to"] for r in ns["closed_versions_df"].collect()] == [moment]
    assert [r["valid_from"] for r in ns["new_versions_df"].collect()] == [moment]
