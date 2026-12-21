"""opportunities_service.py: behavior that mutation batch 548 (a re-score with --kinds all) showed no test
checked: the in-process assessment's defaults (what excellence_assess calls), and a share preview's
permission error that isn't Optimize's ask. Fabric is a stand-in; nothing is sent."""

from __future__ import annotations

import pytest
from test_opportunities import WS
from test_opportunities_service_mutation import make  # noqa: F401 - a fixture


def test_the_in_process_assessment_reads_the_workspace_over_30_days_by_default(make):  # noqa: F811
    s = make(items=[])
    r = s._optimization_assess(workspace_id=WS["id"])
    assert r["days"] == 30
    assert r["scope"]["kind"] != "demo"
    assert [w["id"] for w in r["workspaces"]] == [WS["id"]]
    assert ("get_workspace", WS["id"]) in s.fake.calls


def test_a_share_preview_lets_a_permission_error_that_isnt_an_ask_through(make, monkeypatch):  # noqa: F811
    s = make(items=[])
    r = s.optimization_assess(workspace_id=WS["id"])

    def refused(rows, source):
        raise PermissionError("Sharing is turned off by your organization.")

    monkeypatch.setattr(s, "_optimize_share_analysis", refused)
    with pytest.raises(PermissionError, match="turned off by your organization"):
        s.optimization_share_preview(r["share_id"])
