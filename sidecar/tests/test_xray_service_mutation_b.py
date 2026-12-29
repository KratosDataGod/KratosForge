"""Mutation batch 588 (docs/quality/mutation/batch-588.md): xray_service.py's VACUUM days when a commit is dated
out of step: refused past the bound, raised with a reason inside it, and kept as asked otherwise."""

from __future__ import annotations

import pytest

from fabric_desktop import maintenance, xray_service
from fabric_desktop.xray_service import XRayMixin


@pytest.fixture
def safe_days(monkeypatch):
    answer = {"days": 7}
    monkeypatch.setattr(xray_service, "DeltaTable", lambda uri, storage_options=None: object())
    monkeypatch.setattr(maintenance, "skew_safe_days", lambda table, days: answer["days"])
    return answer


def test_a_skew_past_the_bound_is_refused(safe_days):
    safe_days["days"] = maintenance.MAX_SKEW_DAYS + 1
    with pytest.raises(RuntimeError, match="Fabric's VACUUM would have to keep 366 days of history"):
        XRayMixin._xray_skew_days(None, "u", {}, 7, "the layer's Keep history")


def test_a_skew_inside_the_bound_raises_the_days_with_why(safe_days):
    safe_days["days"] = 30
    assert XRayMixin._xray_skew_days(None, "u", {}, 7, "why") == (
        30, "a commit dated earlier than the one before it (a writer's clock out of step)")


def test_dates_in_order_keep_the_days_and_reason_asked(safe_days):
    assert XRayMixin._xray_skew_days(None, "u", {}, 7, "the layer's Keep history") == (7, "the layer's Keep history")
    safe_days["days"] = 400  # the table's own retention past the bound, dates in order
    assert XRayMixin._xray_skew_days(None, "u", {}, 400, "its own setting") == (400, "its own setting")


@pytest.fixture(autouse=True)
def _own_folders(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))


class _Svc(XRayMixin):
    def __init__(self, root):
        self.root = root
        self._xray_state = None
        self._xray_gate = None
        self.auth = type("Auth", (), {"fabric_token": staticmethod(lambda: "f"),
                                      "storage_token": staticmethod(lambda: "s")})()
        self.progress: list = []

    def _settings(self):
        return {}

    def _xray_annotate(self, saved, refresh=True):
        return saved


def test_pausing_with_no_scan_running_changes_nothing(tmp_path):
    svc = _Svc(tmp_path)
    assert svc.xray_pause(True) == {"running": False, "paused": False, "progress": None, "error": None, "result": None}
    assert svc._xray_state is None


def test_a_scan_starts_at_nothing_done_of_nothing(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(xray_service.threading, "Thread", lambda target, args, daemon: type(
        "T", (), {"start": staticmethod(lambda: started.append(target))})())
    svc = _Svc(tmp_path)
    out = svc.xray(refresh=True)
    assert out["running"] is True and len(started) == 1
    assert out["progress"] == {"phase": "Starting", "done": 0, "total": 0}


def test_a_finished_scan_is_saved_in_a_folder_made_for_it(tmp_path, monkeypatch):
    class Scanner:
        def __init__(self, *a, **kw):
            pass

        def scan(self):
            return {"findings": []}
    monkeypatch.setattr(xray_service.xray, "Scanner", Scanner)
    monkeypatch.setattr(xray_service, "FabricClient", lambda token: None)
    svc = _Svc(tmp_path / "deep" / "app")
    svc.cost_report = lambda days: (_ for _ in ()).throw(RuntimeError("no run logs"))
    svc._xray_share = lambda result, token: None
    svc._xray_run("f", "s")
    assert svc._xray_state == {"running": False}
    assert (tmp_path / "deep" / "app" / "xray.json").is_file()


def test_sharing_findings_starts_at_nothing_done(tmp_path, monkeypatch):
    svc = _Svc(tmp_path)
    svc.central_lakehouse = lambda: {"access": "write", "lakehouse_name": "Central"}
    monkeypatch.setattr(xray_service.xray, "optimize_records", lambda result: {"findings": [1, 2]})
    svc._optimize_write = lambda kind, records, token: {"queued": False, "sent": 2}
    seen = []
    svc._xray_progress = seen.append
    assert svc._xray_share({}, lambda: "s") == {"lakehouse": "Central", "findings": 2}
    assert seen == [{"phase": "Adding findings to Central", "done": 0, "total": 2}]


def test_no_dataflows_listed_keeps_the_lakehouse_with_no_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(xray_service, "FabricClient", lambda token: type(
        "F", (), {"list_items": staticmethod(lambda ws: [{"type": "Lakehouse"}])})())
    why: list[str] = []
    assert _Svc(tmp_path)._staging_dataflows("ws", "lh", "StagingLakehouse", None, why) == []
    assert why and why[0].startswith("Fabric lists no Dataflow Gen2 items in this workspace")


def test_a_risk_check_that_fails_is_unknown_with_its_reason_cut_to_300(tmp_path):
    svc = _Svc(tmp_path)
    svc._wl_token = lambda scopes: None

    def capacity(*a):
        raise RuntimeError("x" * 500)
    svc._risk_capacity = capacity
    out = svc._xray_optimize_risk("ws", "lh", "t", "dbo", "LH", "W", False)
    assert out["can_proceed"] is True and len(out["summary"]) == 300
    assert out["summary"].startswith("The risk check couldn't run: xxx")


def test_past_the_cap_the_oldest_dismissals_go_by_their_time(tmp_path, monkeypatch):
    monkeypatch.setattr(xray_service, "DISMISS_MAX", 3)
    svc = _Svc(tmp_path)
    kept = {"new": {"reason": "", "at": "2001-11-20T00:00:00+00:00"},
            "old": {"reason": "", "at": "2000-01-01T00:00:00+00:00"},
            "mid": {"reason": "", "at": "2000-06-01T00:00:00+00:00"}}
    saved = {}
    svc._settings = lambda: {"xray_dismissed": kept}
    svc._save_settings = lambda **kw: saved.update(kw)
    svc.xray_dismiss("f1", "noise")
    assert sorted(saved["xray_dismissed"]) == ["f1", "mid", "new"]


def test_cost_findings_are_for_the_last_30_days(tmp_path, monkeypatch):
    class Scanner:
        def __init__(self, *a, **kw):
            pass

        def scan(self):
            return {"findings": []}
    asked = []
    monkeypatch.setattr(xray_service.xray, "Scanner", Scanner)
    monkeypatch.setattr(xray_service, "FabricClient", lambda token: None)
    monkeypatch.setattr(xray_service.xray, "cost_findings", lambda report, local: asked.append(report) or [])
    svc = _Svc(tmp_path)
    svc.cost_report = lambda days: asked.append(days) or {"runs": []}
    svc.notebooks = type("N", (), {"list": staticmethod(lambda: [{"name": "nb"}])})()
    svc._xray_share = lambda result, token: None
    svc._xray_run("f", "s")
    assert asked == [30, {"runs": [], "days": 30}] and svc._xray_state == {"running": False}
