"""OE-022: an assessment lists the last X-ray scan's findings in the assessed workspaces (opportunities_service)."""

from __future__ import annotations

from test_opportunities import WS
from test_opportunities_service_mutation import make  # noqa: F401 - the fixture

from fabric_desktop import jsonfile, xray_service

OTHER = "99999999-2222-3333-4444-555555555555"


def _finding(ws: str = WS["id"], table: str = "orders") -> dict:
    return {"kind": "small_files", "severity": "high", "title": f"dbo.{table} has 500 small files", "detail": "d",
            "action": "optimize", "files": 500, "bytes": 1, "workspace_id": ws, "workspace_name": "Sales",
            "lakehouse_id": "lh-1", "lakehouse_name": "Bronze", "schema": "dbo", "table": table}


def _save(s, *findings):
    jsonfile.write_json(s._xray_file, {"scanned": "2026-12-27T10:00:00+00:00", "workspaces": 1, "lakehouses": 1,
                                       "tables": len(findings), "partial": False, "skipped": [], "bytes": 0,
                                       "lakehouse_rows": [], "findings": list(findings)})


def _xray_rules(r):
    return [o for o in r["opportunities"] if o["rule"].startswith("OE-XRAY-")]


def test_the_last_scans_findings_in_the_workspace_are_listed_and_others_left_out(make):  # noqa: F811
    s = make(items=[])
    _save(s, _finding(), _finding(OTHER, "lines"))
    r = s.optimization_assess(workspace_id=WS["id"])
    (o,) = _xray_rules(r)
    assert o["title"] == "dbo.orders has 500 small files" and o["counted"] is False
    assert r["coverage"]["xray_scanned"] == "2026-12-27T10:00:00+00:00" and r["totals"]["workloads_affected"] == 0


def test_a_dismissed_or_removed_finding_isnt_raised_again(make):  # noqa: F811
    s = make(items=[])
    a, b = _finding(), _finding(table="lines")
    _save(s, a, b)
    s._save_settings(xray_dismissed={xray_service._finding_id(a): {"reason": "fine", "at": "2026-12-27T11:00:00+00:00"}},
                     xray_removed={xray_service._finding_id(b): "2026-12-27T11:00:00+00:00"})
    assert _xray_rules(s.optimization_assess(workspace_id=WS["id"])) == []


def test_no_scan_adds_nothing_and_the_demo_takes_none(make):  # noqa: F811
    s = make(items=[])
    r = s.optimization_assess(workspace_id=WS["id"])
    assert _xray_rules(r) == [] and r["coverage"]["xray_scanned"] is None
    _save(s, _finding())
    assert s.optimization_assess(demo=True)["coverage"]["xray_scanned"] is None


def test_table_stats_in_the_workspace_find_copies_and_others_are_left_out(make):  # noqa: F811
    s = make(items=[])
    stat = {"workspace_name": "Sales", "schema": "dbo", "table": "orders", "rows": 5000, "bytes": 1, "files": 1,
            "schema_fp": "fp", "columns": 3, "last_write": None}
    _save(s)
    scan = jsonfile.read_json(s._xray_file, None)
    scan["table_stats"] = [stat | {"workspace_id": WS["id"], "lakehouse_id": "a", "lakehouse_name": "A"},
                           stat | {"workspace_id": WS["id"], "lakehouse_id": "b", "lakehouse_name": "B"},
                           stat | {"workspace_id": OTHER, "lakehouse_id": "c", "lakehouse_name": "C"}, "junk"]
    jsonfile.write_json(s._xray_file, scan)
    (o,) = [o for o in s.optimization_assess(workspace_id=WS["id"])["opportunities"] if o["rule"] == "OE-DUP-TABLE"]
    assert [a["item_id"] for a in o["artifacts"]] == ["a", "b"]
