"""Mutation batch 619: calibration.py, the comparison rules (ESI-201) at their edges
(docs/quality/mutation/batch-619.md): a Fabric run exactly 90 days old, a tolerance of 0, a CU figure of an
unknown kind, the clock a caller passes, and the volume rule for estimated Fabric runs."""

from __future__ import annotations

import datetime as dt

from fabric_desktop import calibration
from fabric_desktop import measurement as ms
from tests.test_calibration_comparison import NOW, RUN, fabric


def _at(delta):
    return (NOW - delta).isoformat()


def test_a_fabric_run_exactly_90_days_old_counts_and_one_a_second_older_doesnt():
    edge = dict(fabric("f1", 100), at=_at(dt.timedelta(days=90)))
    assert calibration.check_baseline(RUN, edge, now=NOW)["counts"] is True
    older = dict(fabric("f1", 100), at=_at(dt.timedelta(days=90, seconds=1)))
    c = calibration.check_baseline(RUN, older, now=NOW)
    assert c["counts"] is False and c["reason"] == "It ran more than 90 days ago."


def test_a_tolerance_of_zero_is_allowed_and_passes_equal_volumes():
    out = calibration.volume_check({"rows": 10}, {"rows": 10}, tolerance=0)
    assert out["status"] == calibration.PASSED
    assert calibration.volume_check({"rows": 10}, {"rows": 11}, tolerance=0)["status"] == calibration.FAILED


def test_a_cu_figure_of_an_unknown_classification_is_named_as_such():
    cu = {"classification": "guessed", "unit": ms.CU_SECONDS, "value": 5, "metric": "fabric_job_cu"}
    c = calibration.check_baseline(RUN, dict(fabric("f1", 100), cu=cu), now=NOW)
    assert c["reason"] == "Its CU has an unknown classification ('guessed')."


def test_the_clock_the_caller_passes_is_the_one_used():
    then = dt.datetime(2020, 3, 1, 12, tzinfo=dt.timezone.utc)
    run = dict(RUN, at="2020-02-29T10:00:00+00:00")
    base = dict(fabric("f1", 100), at=(then - dt.timedelta(days=1)).isoformat())
    out = calibration.calibrate_comparable(run, [base], now=then)
    assert out["counted"] == ["f1"] and out["excluded"] == []
    assert out["cu"]["classification"] == ms.ESTIMATED


def test_estimated_fabric_runs_used_have_their_volume_rule_stated():
    run = dict(RUN, rows=100)
    base = fabric("f1", 100, classification=ms.ESTIMATED, rows=100)
    out = calibration.calibrate_comparable(run, [base], now=NOW)
    assert out["counted"] == ["f1"]
    assert ("The input data volume of 1 of the 1 Fabric runs used is within 25% of this run's."
            in out["cu"]["assumptions"])
