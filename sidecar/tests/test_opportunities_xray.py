"""OE-022: Estate X-ray findings as opportunities, with no run time or CU claimed."""

from __future__ import annotations

from test_opportunities import NOW, WS, _run

from fabric_desktop import xray
from fabric_desktop.opportunities import assess, model, xray_bridge

LH = {"workspace_id": WS["id"], "workspace_name": "Sales", "lakehouse_id": "lh-1", "lakehouse_name": "Bronze"}
T = LH | {"schema": "dbo", "table": "orders"}


def _scan(*findings: dict) -> dict:
    return {"scanned": "2026-10-31T12:00:00+00:00", "findings": list(findings)}


def _health(**h) -> dict:
    return {"exists": True, "advice": [], "files": 10, "bytes": 1000, "avg_file_bytes": 100.0} | h


def test_small_files_and_vacuum_from_a_real_table_finding_are_storage_opportunities():
    found = xray.table_findings(T, _health(advice=["many small files"], files=500, versions_since_vacuum=40), NOW)
    opps = xray_bridge.from_xray(_scan(*found))
    assert [o["rule"] for o in opps] == ["OE-XRAY-SMALL-FILES", "OE-XRAY-VACUUM"]
    small = opps[0]
    assert (small["category"], small["action"], small["confidence"]) == ("storage_layout", "optimize_in_place", "high")
    assert small["current"] == "dbo.orders in Bronze is stored in 500 small files."
    assert small["artifacts"] == [{"workspace_id": WS["id"], "item_id": "lh-1", "type": "Lakehouse", "name": "Bronze",
                                   "role": "change"}]
    assert small["evidence"][0]["detail"]["files"] == 500
    assert small["evidence"][0]["source"].endswith("on 2026-10-31T12:00:00+00:00")
    assert small["affects"] == [] and small["impact"]["basis"] == "storage" and "run_seconds_per_month" not in small["impact"]
    assert small["next_step"]["items"][0]["type"] == "Lakehouse"
    assert all(model.problems(o) == [] for o in opps)


def test_each_table_gets_its_own_id_and_the_same_table_the_same_id():
    a = xray.table_findings(T, _health(advice=["small files"]), NOW)
    b = xray.table_findings(T | {"table": "lines"}, _health(advice=["small files"]), NOW)
    ids = [o["id"] for o in xray_bridge.from_xray(_scan(*a, *b))]
    assert len(set(ids)) == 2
    assert xray_bridge.from_xray(_scan(*a))[0]["id"] == ids[0]


def test_stale_empty_and_staging_are_eliminate_with_their_confidence():
    stale = xray.table_findings(T, _health(last_write="2026-08-01T00:00:00Z"), NOW)
    empty = LH | {"kind": "empty", "severity": "low", "title": "Bronze is empty", "detail": "No tables.", "action": "open"}
    staging = xray.staging_findings([
        LH | {"lakehouse_id": "s1", "lakehouse_name": "StagingLakehouseForDataflows_20250101000000"},
        LH | {"lakehouse_id": "s2", "lakehouse_name": "StagingLakehouseForDataflows_20260101000000"}])
    got = {o["rule"]: o for o in xray_bridge.from_xray(_scan(*stale, empty, *staging))}
    assert (got["OE-XRAY-STALE"]["action"], got["OE-XRAY-STALE"]["confidence"]) == ("eliminate", "low")
    assert (got["OE-XRAY-EMPTY"]["action"], got["OE-XRAY-EMPTY"]["confidence"]) == ("eliminate", "medium")
    assert got["OE-XRAY-STAGING"]["artifacts"][0]["item_id"] == "s1"
    assert "StagingLakehouseForDataflows_20260101000000" in got["OE-XRAY-STAGING"]["current"]


def test_access_cost_and_non_delta_findings_and_no_scan_give_nothing():
    unid = xray.table_findings(T, {"exists": False}, NOW)
    access = {"kind": "access", "severity": "medium", "title": "Guest x has access", "detail": ""}
    cost = {"kind": "cost", "severity": "low", "title": "Costly", "detail": ""}
    assert xray_bridge.from_xray(_scan(*unid, access, cost)) == []
    assert xray_bridge.from_xray(None) == [] and xray_bridge.from_xray({}) == []


def test_assess_lists_xray_opportunities_without_counting_them_in_the_totals():
    found = xray.table_findings(T, _health(advice=["small files"], files=300), NOW)
    r = assess.assess([{"workspace": WS, "items": [], "definitions": {}, "jobs": {}}], usage_imports=[], price=None,
                      now=NOW, xray=_scan(*found))
    (o,) = r["opportunities"]
    assert o["rule"] == "OE-XRAY-SMALL-FILES" and o["counted"] is False and o["overlaps"] == []
    assert r["totals"]["workloads_affected"] == 0 and r["counts"]["counted"] == 0
    assert r["coverage"]["xray_scanned"] == "2026-10-31T12:00:00+00:00"
    assert _run([])["coverage"]["xray_scanned"] is None
