"""OPT-005: Overview's figures from the shared tables. Savings are grouped by classification and
never added together; Potential and Unknown are counts, never savings; every figure is scoped to the
workspaces the person can open."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from fabric_desktop import audit, server
from fabric_desktop.optimize import setup
from fabric_desktop.optimize.installation import Installation
from fabric_desktop.optimize.lakehouse import LocalLakehouse
from fabric_desktop.optimize.shared import Shared

LATER = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)


@pytest.fixture
def lake(tmp_path: Path) -> LocalLakehouse:
    lh = LocalLakehouse(tmp_path / "lakehouse")
    setup.initialize(lh, Installation(tmp_path / "setup" / "optimize"), approve=True)
    return lh


def pc(tmp_path, name, lake):
    return Shared(lake, Installation(tmp_path / name / "optimize"))


def rec(ws, item, rule, kind):
    return {"workspace_id": ws, "item_id": item, "rule_id": rule, "target": "dbo.t", "kind": kind}


def found(ws, item, rule):
    return {"workspace_id": ws, "item_id": item, "rule_id": rule, "target": "dbo.t", "severity": "high", "title": rule}


def scan(me, run_id, items, finished_at=None):
    findings = [found(*i) for i in items]
    arts = [{"workspace_id": f["workspace_id"], "item_id": f["item_id"], "item_type": "Lakehouse", "display_name": "x"} for f in findings]
    recs = [rec(*i, "optimize" if i[2] == "small_files" else "vacuum") for i in items]
    finished_at = finished_at or dt.datetime.now(dt.timezone.utc).isoformat()
    return me.record_analysis({"run_id": run_id, "started_at": finished_at, "finished_at": finished_at}, arts, findings, recs)


def saving(me, lake, sid, cls, value, unit="cu_hours", ws="w1", rec_id=None, **extra):
    setup.write(lake, me.installation, "savings", [{
        "record_id": sid, "savings_id": sid, "classification": cls, "value": value, "unit": unit, "workspace_id": ws,
        "workload_key": f"nb-{sid}", "method": "Fabric job CU, measured", "metric": "fabric_job_cu",
        "assumptions": "same code revision", "baseline_runs": 2, "compared_runs": 2, "recommendation_id": rec_id,
        "period_end": f"2026-12-1{sid[-1]}T00:00:00Z"} | extra])


def test_registered_and_read_only():
    assert "optimize_dashboard" in server.METHODS and not audit.audited("optimize_dashboard")


def test_nothing_recorded_gives_empty_groups_not_zero_savings(tmp_path, lake):
    d = pc(tmp_path, "a", lake).dashboard(now_=LATER)
    assert d["work"] == {"days": 30, "open_findings": 0, "open_by_rule": [], "fixed": 0, "fixed_by_kind": [],
                         "dismissed": 0, "installations": 0, "last_analysis": None}
    assert d["savings"]["measured"] == {"rows": 0, "totals": [], "evidence": [], "left_out": {"corrected": 0, "older": 0}}
    assert d["savings"]["estimated"]["totals"] == []
    assert d["savings"]["potential"] == {"recommendations": 0} and d["savings"]["unknown"] == {"fixes": 0}


def test_work_done_counts_open_fixed_dismissed_and_installations(tmp_path, lake):
    a, b = pc(tmp_path, "a", lake), pc(tmp_path, "b", lake)
    scan(a, "r1", [("w1", "i1", "small_files"), ("w1", "i2", "small_files"), ("w1", "i3", "needs_vacuum"), ("w2", "i4", "small_files")])
    scan(b, "r2", [("w1", "i5", "empty")])
    recs = {r["artifact_key"]: r for r in a.recommendations(include_closed=True)}
    a.set_recommendation_state(recs["w1/i1"]["recommendation_id"], "applied")
    a.set_recommendation_state(recs["w1/i3"]["recommendation_id"], "dismissed", "kept on purpose")
    d = a.dashboard(["w1"], now_=LATER)
    w = d["work"]
    assert w["open_findings"] == 2 and w["open_by_rule"] == [{"name": "empty", "count": 1}, {"name": "small_files", "count": 1}]
    assert w["fixed"] == 1 and w["fixed_by_kind"] == [{"name": "optimize", "count": 1}]
    assert w["dismissed"] == 1 and w["installations"] == 2 and w["last_analysis"]
    assert d["savings"]["potential"] == {"recommendations": 2}
    assert d["savings"]["unknown"] == {"fixes": 1}  # a fix with no savings row: its effect isn't known
    # w2's finding isn't counted for someone who can't open w2; with every workspace it is.
    assert a.dashboard(None, now_=LATER)["work"]["open_findings"] == 3


def test_old_fixes_fall_out_of_the_window(tmp_path, lake):
    a = pc(tmp_path, "a", lake)
    scan(a, "r1", [("w1", "i1", "small_files")])
    a.set_recommendation_state(a.recommendations()[0]["recommendation_id"], "applied")
    d = a.dashboard(["w1"], now_=LATER + dt.timedelta(days=40))
    assert d["work"]["fixed"] == 0 and d["work"]["installations"] == 0
    assert d["savings"]["unknown"] == {"fixes": 1}  # still a fix with no baseline, whenever it was made


def test_savings_are_grouped_never_added_and_scoped(tmp_path, lake):
    a = pc(tmp_path, "a", lake)
    scan(a, "r1", [("w1", "i1", "small_files")])
    rid = a.recommendations()[0]["recommendation_id"]
    a.set_recommendation_state(rid, "applied")
    saving(a, lake, "s1", "measured", 1.1, rec_id=rid)
    saving(a, lake, "s2", "measured", 2.0)
    saving(a, lake, "s3", "measured", 30.0, unit="seconds")
    saving(a, lake, "s4", "estimated", 11.8)
    saving(a, lake, "s5", "measured", 99.0, ws="w2")    # a workspace this person can't open
    saving(a, lake, "s6", "measured", 5.0, ws=None)     # no workspace: can't be checked, so hidden
    saving(a, lake, "s7", "measured", None)             # no figure
    s = a.dashboard(["w1"], now_=LATER)["savings"]
    assert s["measured"]["totals"] == [{"unit": "cu_hours", "value": 3.1}, {"unit": "seconds", "value": 30.0}]
    assert s["measured"]["rows"] == 3 and [e["savings_id"] for e in s["measured"]["evidence"]] == ["s3", "s2", "s1"]
    assert s["measured"]["evidence"][0]["method"] == "Fabric job CU, measured"
    assert s["estimated"]["totals"] == [{"unit": "cu_hours", "value": 11.8}]
    assert s["unknown"] == {"fixes": 0}  # its fix now has a savings row
    assert "total" not in s and set(s) == {"measured", "estimated", "potential", "unknown"}
    every = a.dashboard(None, now_=LATER)["savings"]["measured"]["totals"]
    assert {"unit": "cu_hours", "value": 107.1} in every  # unscoped (engine-only) reads see every row with a figure


def test_a_corrected_or_reversed_saving_is_left_out_not_shown_at_its_first_figure(tmp_path, lake):
    a = pc(tmp_path, "a", lake)
    saving(a, lake, "s1", "measured", 4.0)
    saving(a, lake, "s2", "measured", 1.5)
    # The ledger's reversal of s1: no figure of its own here, it names the row it undoes.
    saving(a, lake, "r3", "measured", None, unit=None, event_type="reversal", corrects="s1", workload_key="nb-s1")
    m = a.dashboard(["w1"], now_=LATER)["savings"]["measured"]
    assert m["totals"] == [{"unit": "cu_hours", "value": 1.5}]
    assert [e["savings_id"] for e in m["evidence"]] == ["s2"] and m["left_out"] == {"corrected": 1, "older": 0}
    # A correction that carries its own figure in value still isn't added: the chain's head isn't a row here.
    saving(a, lake, "c4", "measured", 9.0, event_type="correction", corrects="s2", workload_key="nb-s2")
    m = a.dashboard(["w1"], now_=LATER)["savings"]["measured"]
    assert m["totals"] == [] and m["rows"] == 0 and m["left_out"]["corrected"] == 2


def test_percent_rows_are_shown_one_by_one_never_added(tmp_path, lake):
    a = pc(tmp_path, "a", lake)
    saving(a, lake, "s1", "measured", 40.0, unit="percent")
    saving(a, lake, "s2", "measured", 25.0, unit="percent")
    saving(a, lake, "s3", "measured", 2.0)
    m = a.dashboard(["w1"], now_=LATER)["savings"]["measured"]
    assert m["totals"] == [{"unit": "cu_hours", "value": 2.0}]
    assert sorted(e["value"] for e in m["evidence"] if e["unit"] == "percent") == [25.0, 40.0] and m["rows"] == 3


def test_measured_without_its_runs_shows_as_estimated(tmp_path, lake):
    a = pc(tmp_path, "a", lake)
    saving(a, lake, "s1", "measured", 3.0, baseline_runs=None)
    saving(a, lake, "s2", "measured", 2.0, compared_runs=0)
    saving(a, lake, "s3", "measured", 1.0)
    s = a.dashboard(["w1"], now_=LATER)["savings"]
    assert s["measured"]["totals"] == [{"unit": "cu_hours", "value": 1.0}]
    assert s["estimated"]["totals"] == [{"unit": "cu_hours", "value": 5.0}]
    assert {e["savings_id"]: e["stored_as"] for e in s["estimated"]["evidence"]} == {"s1": "measured", "s2": "measured"}


def test_the_same_workload_measured_again_counts_its_latest_period_once(tmp_path, lake):
    a = pc(tmp_path, "a", lake)
    saving(a, lake, "s1", "measured", 3.0, workload_key="nb-x", counts_for="job-x")
    saving(a, lake, "s2", "measured", 3.5, workload_key="nb-x", counts_for="job-x")   # later period_end
    saving(a, lake, "s3", "measured", 1.0, workload_key="nb-x", counts_for="job-y")   # another cloud run it stands for
    m = a.dashboard(["w1"], now_=LATER)["savings"]["measured"]
    assert m["totals"] == [{"unit": "cu_hours", "value": 4.5}]
    assert [e["savings_id"] for e in m["evidence"]] == ["s3", "s2"] and m["left_out"] == {"corrected": 0, "older": 1}


def test_when_the_latest_period_is_reversed_the_earlier_one_counts_again(tmp_path, lake):
    a = pc(tmp_path, "a", lake)
    saving(a, lake, "s1", "measured", 3.0, workload_key="nb-x", counts_for="job-x")
    saving(a, lake, "s2", "measured", 3.5, workload_key="nb-x", counts_for="job-x")
    saving(a, lake, "r3", "measured", None, unit=None, event_type="reversal", corrects="s2", workload_key="nb-x")
    m = a.dashboard(["w1"], now_=LATER)["savings"]["measured"]
    assert m["totals"] == [{"unit": "cu_hours", "value": 3.0}]
    assert [e["savings_id"] for e in m["evidence"]] == ["s1"] and m["left_out"] == {"corrected": 1, "older": 0}
