"""Pre-run risk paths that the batch 560 re-score showed no test checked: a blocked capacity's own status text,
at most five cells of evidence for running on this PC instead, and runs ordered newest first."""

from __future__ import annotations

import datetime as dt

from fabric_desktop import risk

NOW = dt.datetime(2026, 11, 28, 12, 0, tzinfo=dt.timezone.utc)


def test_a_blocked_capacity_says_its_status_text_when_only_that_is_given():
    f = {"where": "fabric", "capacity": {"access": "no_workspace", "status_text": "Assign a workspace first."}}
    got = risk.check_capacity(f, NOW)
    assert got["outcome"] == risk.BLOCKED and got["detail"] == "Assign a workspace first."
    both = risk.check_capacity({"where": "fabric", "capacity": {"access": "no_workspace", "status_text": "S",
                                                                "access_text": "A"}}, NOW)
    assert both["detail"] == "S"
    neither = risk.check_capacity({"where": "fabric", "capacity": {"access": "no_workspace"}}, NOW)
    assert neither["detail"] == "No workspace is assigned"


def _cells(n):
    return [{"cell": i + 1, "text": f"t{i + 1}"} for i in range(n)]


def test_running_on_this_pc_instead_lists_at_most_five_cells():
    needs = {"where": "fabric", "compatibility": {"fabric": {}, "local": {"reasons": _cells(6)}}}
    alt = {x["check"]: x for x in risk.check_compatibility(needs)}["local_alternative"]
    assert alt["title"] == "Needs Fabric" and alt["evidence"] == [f"Cell {i}: t{i}" for i in range(1, 6)]
    unsure = {"where": "fabric", "compatibility": {"fabric": {}, "local": {"unknown": _cells(6)}}}
    alt = {x["check"]: x for x in risk.check_compatibility(unsure)}["local_alternative"]
    assert alt["title"] == "Not known whether this PC could run it"
    assert alt["evidence"] == [f"Cell {i}: t{i}" for i in range(1, 6)]


def test_runs_are_read_newest_first_whatever_order_they_come_in():
    runs = [{"state": "failed", "started_at": "2026-11-27T10:00:00Z", "message": "boom"},
            {"state": "succeeded", "started_at": "2026-11-28T10:00:00Z"}]
    got = risk.check_history({"runs": runs}, {}, NOW)
    assert "failures" not in {x["check"] for x in got}
    running = [{"state": "running", "started_at": "2026-11-28T09:00:00Z", "ran_on": "a"},
               {"state": "running", "started_at": "2026-11-28T11:00:00Z", "ran_on": "b"}]
    going = {x["check"]: x for x in risk.check_history({"runs": running}, {}, NOW)}["concurrency"]
    assert going["evidence"][0] == "b · started 2026-11-28T11:00:00Z"
    assert going["detail"].startswith("A run of this workload started 60 minutes ago and hasn't finished.")
