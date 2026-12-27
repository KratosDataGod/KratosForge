"""OE-SCHED-OVERLAP: a workload whose scheduled runs start while its last one is still going (OE-011)."""

from __future__ import annotations

import datetime as dt

from test_opportunities import NOW, _daily, _nb, _pl, _run

from fabric_desktop.opportunities import analyzers

CODE = ["df = spark.read.table('bronze')\ndf.write.mode('append').saveAsTable('silver')\n"]


def _over(r: dict) -> list[dict]:
    return [o for o in r["opportunities"] if o["rule"] == "OE-SCHED-OVERLAP"]


def _job(start: dt.datetime, seconds: float | None, invoke: str = "Scheduled") -> dict:
    j = {"invokeType": invoke, "status": "Completed" if seconds is not None else "InProgress",
         "startTimeUtc": start.isoformat()}
    if seconds is not None:
        j["endTimeUtc"] = (start + dt.timedelta(seconds=seconds)).isoformat()
    return j


def _two_schedules(days: int, offset: float = 30) -> list[dict]:
    """Daily runs of 10 minutes, each started again ``offset`` seconds later by a second schedule."""
    out = []
    for d in range(1, days + 1):
        start = NOW - dt.timedelta(days=d)
        out += [_job(start, 600), _job(start + dt.timedelta(seconds=offset), 600)]
    return out


def _hourly_long(hours: int) -> list[dict]:
    """Hourly runs that each take 90 minutes: one schedule, more frequent than a run takes."""
    return [_job(NOW - dt.timedelta(hours=h), 5400) for h in range(2, hours + 2)]


def test_two_schedules_on_one_pipeline_overlap_within_a_minute():
    (o,) = _over(_run([("p1", "DataPipeline", "Nightly", _pl("Nightly", []), _two_schedules(5))]))
    assert o["title"] == "Nightly starts scheduled runs while its last run is still going"
    assert o["current"] == ("5 of Nightly's 10 scheduled runs in the last 30 days started while an earlier scheduled "
                            "run was still running.")
    assert (o["category"], o["action"], o["confidence"]) == ("scheduling", "eliminate", "medium")
    kinds = [e["kind"] for e in o["evidence"]]
    assert kinds[0] == "overlapping_runs" and kinds.count("overlap") == analyzers.OVERLAP_SHOWN
    assert "same_minute" in kinds and o["evidence"][0]["detail"]["same_minute"] == 5
    assert o["next_step"]["label"] == "Open the pipeline" and o["affects"] == ["p1"]
    # how many runs are redundant isn't measured: no saving is claimed
    assert o["impact"]["basis"] == "part of the workload" and o["impact"]["realizable"] is False
    assert o["impact"]["run_seconds_per_month"]["value"] is None


def test_a_schedule_more_frequent_than_the_run_is_low_confidence_and_optimized():
    (o,) = _over(_run([("n1", "Notebook", "Hourly load", _nb(CODE), _hourly_long(4))]))
    assert (o["action"], o["confidence"]) == ("optimize_in_place", "low")
    assert "same_minute" not in [e["kind"] for e in o["evidence"]]
    assert o["evidence"][0]["detail"]["overlapping"] == 3 and o["next_step"]["label"] == "Open the notebook"


def test_one_overlap_manual_runs_unread_history_or_no_overlap_arent_flagged():
    one = _daily(30, 600) + [_job(NOW - dt.timedelta(days=1, seconds=-60), 600)]
    assert _over(_run([("p1", "DataPipeline", "P", _pl("P", []), one)])) == []
    manual = [j | {"invokeType": "Manual"} for j in _two_schedules(5)]
    assert _over(_run([("p1", "DataPipeline", "P", _pl("P", []), manual)])) == []
    assert _over(_run([("p1", "DataPipeline", "P", _pl("P", []), None)])) == []
    assert _over(_run([("p1", "DataPipeline", "P", _pl("P", []), _daily(30, 600))])) == []


def test_a_run_still_going_counts_as_running_until_now():
    jobs = [_job(NOW - dt.timedelta(hours=5), None), _job(NOW - dt.timedelta(hours=3), 600),
            _job(NOW - dt.timedelta(hours=1), 600)]
    (o,) = _over(_run([("p1", "DataPipeline", "P", _pl("P", []), jobs)]))
    assert o["evidence"][0]["detail"]["overlapping"] == 2
    assert o["evidence"][1]["detail"]["overlapped"] == (NOW - dt.timedelta(hours=5)).isoformat(timespec="seconds")


def test_past_the_listed_overlaps_the_rest_are_counted():
    (o,) = _over(_run([("p1", "DataPipeline", "P", _pl("P", []), _two_schedules(7))]))
    more = next(e for e in o["evidence"] if e["kind"] == "more_overlaps")
    assert more["text"] == "2 more overlapping runs weren't listed, because only the first 5 are."


def test_a_run_that_ended_without_an_end_time_isnt_still_running():
    for status in ("Failed", "Cancelled", "Deduped", "NotStarted"):
        stuck = {"invokeType": "Scheduled", "status": status,
                 "startTimeUtc": (NOW - dt.timedelta(days=20, hours=1)).isoformat()}
        assert _over(_run([("p1", "DataPipeline", "P", _pl("P", []), [stuck] + _daily(19, 600))])) == []


def test_only_notebooks_and_pipelines_are_judged():
    assert _over(_run([("m1", "SemanticModel", "Model", None, _two_schedules(5))])) == []


def test_a_run_starting_exactly_when_the_last_one_ends_doesnt_overlap():
    jobs = [_job(NOW - dt.timedelta(hours=h), 3600) for h in range(1, 6)]
    assert _over(_run([("p1", "DataPipeline", "P", _pl("P", []), jobs)])) == []


def test_six_overlaps_list_five_and_count_one_more():
    (o,) = _over(_run([("p1", "DataPipeline", "P", _pl("P", []), _two_schedules(6))]))
    more = next(e for e in o["evidence"] if e["kind"] == "more_overlaps")
    assert more["text"] == "1 more overlapping run wasn't listed, because only the first 5 are."


def test_same_minute_is_measured_from_the_run_just_before_not_the_long_one():
    t0 = NOW - dt.timedelta(days=2)
    jobs = [_job(t0, 3 * 3600), _job(t0 + dt.timedelta(hours=1), 300),
            _job(t0 + dt.timedelta(hours=1, seconds=30), 300)]
    (o,) = _over(_run([("p1", "DataPipeline", "P", _pl("P", []), jobs)]))
    assert o["evidence"][0]["detail"]["same_minute"] == 1
