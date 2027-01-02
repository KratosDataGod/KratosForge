"""OPT-007: Settings > Optimize lakehouses, the rest. Check all reads every connected lakehouse and
writes nothing to any of them; Upgrade lists what it adds and runs only with approve and the confirm
of that plan; Discard drops only the rows waiting on this PC that the person was shown."""

from __future__ import annotations

import polars as pl
import pytest

from fabric_desktop import app_settings, audit
from fabric_desktop.optimize import schema, setup
from fabric_desktop.optimize.lakehouse import LocalLakehouse
from fabric_desktop.optimize.outbox import LOCAL_EXECUTIONS, Outbox
from fabric_desktop.optimize.registry import Registry
from fabric_desktop.optimize_service import CHANGED_PENDING, CHANGED_PLAN
from fabric_desktop.service import Service


class Denied(Exception):
    def __init__(self):
        super().__init__("403 Forbidden")


@pytest.fixture
def svc(tmp_path, monkeypatch):
    monkeypatch.setattr(app_settings, "policy_path", lambda: tmp_path / "policy.json")
    monkeypatch.setattr(app_settings, "user_path", lambda: tmp_path / "user.json")
    s = Service(root=tmp_path / "app")
    lakes = tmp_path / "onelake"
    broken: dict[str, Exception] = {}

    def lake(self, ws, lh, schemas=None, token=None):
        if lh in broken:
            raise broken[lh]
        return LocalLakehouse(lakes / ws / lh, schemas is not False)

    monkeypatch.setattr(Service, "_optimize_lake", lake)
    s.broken = broken
    s.lake = lambda ws, lh: LocalLakehouse(lakes / ws / lh)
    return s


def connect(svc, ws, lh, name, access="write"):
    lake = svc.lake(ws, lh)
    setup.initialize(lake, svc.optimize_installation, approve=True)
    svc.optimize_registry.add({"workspace_id": ws, "workspace_name": ws.upper(), "lakehouse_id": lh, "lakehouse_name": name,
                               "schemas": True, "schema_version": schema.latest(), "access": access}, activate=False)
    return lake


def newer_app(monkeypatch):
    """This app gains a schema version: a table and a column on findings. Lakehouses set up before
    are then on the older schema."""
    nxt = schema.latest() + 1
    monkeypatch.setattr(schema, "MIGRATIONS", schema.MIGRATIONS + [schema.Migration(
        nxt, "Rule packs", {"rule_packs": {"pack": pl.String}, "findings": {"owner": pl.String}})])
    return nxt


def rows(lake, table):
    df = lake.rows(table)
    return 0 if df is None else len(df)


def queue(svc, lh, n):
    for i in range(n):
        svc.optimize_outbox.add(lh, LOCAL_EXECUTIONS, {"rows": [{"execution_id": f"{lh}-{i}-{j}"} for j in range(2)]},
                                "Fabric was busy (throttled) token=abc.def.ghi", "pending")


def test_calls_are_registered_and_the_two_changes_are_audited():
    from fabric_desktop import server
    for m in ("optimize_check_all", "optimize_upgrade_plan", "optimize_upgrade", "optimize_discard_pending"):
        assert m in server.METHODS
    assert not audit.audited("optimize_check_all") and not audit.audited("optimize_upgrade_plan")
    assert audit.audited("optimize_upgrade") and audit.audited("optimize_discard_pending")


def test_status_shows_what_waits_for_each_lakehouse_with_a_confirm(svc):
    connect(svc, "w1", "lh-a", "Central")
    connect(svc, "w2", "lh-b", "EMEA")
    queue(svc, "lh-b", 3)
    s = svc.optimize_status()
    assert s["app_schema_version"] == schema.latest()
    by = {c["lakehouse_id"]: c["pending"] for c in s["connections"]}
    assert by["lh-a"]["pending"] == 0 and by["lh-a"]["confirm"] == ""
    assert by["lh-b"]["pending"] == 3 and by["lh-b"]["pending_rows"] == 6 and len(by["lh-b"]["confirm"]) == 32
    assert "abc.def.ghi" not in (by["lh-b"]["last_error"] or "")


def test_check_all_reads_every_lakehouse_and_writes_nothing_to_them(svc, monkeypatch):
    a = connect(svc, "w1", "lh-a", "Central")
    b = connect(svc, "w2", "lh-b", "EMEA")
    connect(svc, "w3", "lh-r", "Guest", access="read")
    connect(svc, "w4", "lh-x", "Old")
    connect(svc, "w5", "lh-e", "Flaky")
    svc.optimize_registry.activate("lh-b")
    svc.broken["lh-x"] = Denied()
    svc.broken["lh-e"] = ConnectionError("network down")
    before = {t: (rows(a, t), rows(b, t)) for t in ("fdopt_installations", "fdopt_audit", "fdopt_schema_version")}
    order = [c["lakehouse_id"] for c in svc.optimize_registry.all()]
    nxt = newer_app(monkeypatch)
    out = svc.optimize_check_all()
    res = {r["lakehouse_id"]: r for r in out["results"]}
    old = nxt - 1
    assert res["lh-a"]["state"] == setup.UPGRADE
    assert res["lh-a"]["message"] == (f"Schema {old}. This version of KratosForge writes schema {nxt}. "
                                      "Upgrade it to keep writing here.")
    assert res["lh-x"] == {"lakehouse_id": "lh-x", "state": "no_access",
                           "message": "You no longer have access to this workspace. Ask its admin, or disconnect it."}
    assert res["lh-e"]["state"] == "error" and res["lh-e"]["message"] == "Couldn't check it: network down"
    # Nothing was written to any lakehouse, and this PC's list keeps its order and active one.
    assert {t: (rows(a, t), rows(b, t)) for t in before} == before
    assert [c["lakehouse_id"] for c in svc.optimize_registry.all()] == order
    assert svc.optimize_registry.active()["lakehouse_id"] == "lh-b"
    notes = {c["lakehouse_id"]: c for c in out["status"]["connections"]}
    assert notes["lh-x"]["access"] == "none" and notes["lh-x"]["check"]["state"] == "no_access"
    assert notes["lh-e"]["access"] == "write"  # a failure that may pass doesn't change what was proved
    assert notes["lh-a"]["access"] == "read" and notes["lh-a"]["checked_at"]


def test_check_all_on_current_lakehouses_keeps_proved_write_and_never_claims_it(svc):
    connect(svc, "w1", "lh-a", "Central")
    connect(svc, "w3", "lh-r", "Guest", access="read")
    res = {r["lakehouse_id"]: r for r in svc.optimize_check_all()["results"]}
    found = len(schema.expected())
    assert res["lh-a"] == {"lakehouse_id": "lh-a", "schema_version": schema.latest(), "app_schema_version": schema.latest(),
                           "access": "write", "state": setup.READY, "message": f"Can read and write. All {found} tables found."}
    assert res["lh-r"]["access"] == "read" and res["lh-r"]["message"] == f"Can read it. All {found} tables found."


def test_check_all_says_a_newer_lakehouse_is_read_only(svc, monkeypatch):
    nxt = newer_app(monkeypatch)
    connect(svc, "w1", "lh-n", "New")
    monkeypatch.setattr(schema, "MIGRATIONS", schema.MIGRATIONS[:-1])  # an older app again
    res = svc.optimize_check_all()["results"][0]
    assert res["state"] == setup.NEWER and res["access"] == "read"
    assert res["message"] == f"Schema {nxt} is newer than this app. It opens read-only until you update KratosForge."


def test_check_all_and_upgrade_respect_the_policy(svc, monkeypatch):
    connect(svc, "w1", "lh-a", "Central")
    monkeypatch.setattr(app_settings, "value", lambda key: False if key == "allow_optimize_lakehouse" else None)
    with pytest.raises(PermissionError, match="turned off"):
        svc.optimize_check_all()
    with pytest.raises(PermissionError, match="turned off"):
        svc.optimize_upgrade("lh-a", approve=True, confirm="x")


def test_upgrade_plan_lists_exactly_what_it_adds(svc, monkeypatch):
    connect(svc, "w1", "lh-a", "Central")
    assert svc.optimize_upgrade_plan("lh-a")["upgradable"] is False
    assert svc.optimize_upgrade_plan("lh-a")["confirm"] == ""
    nxt = newer_app(monkeypatch)
    plan = svc.optimize_upgrade_plan("lh-a")
    assert plan["upgradable"] and plan["from"] == nxt - 1 and plan["to"] == nxt
    assert plan["add_tables"] == ["fdopt_rule_packs"]
    assert plan["add_columns"] == {"fdopt_findings": ["owner"]}
    assert len(plan["confirm"]) == 32
    with pytest.raises(LookupError):
        svc.optimize_upgrade_plan("lh-unknown")


def test_upgrade_runs_only_with_approve_and_the_plans_confirm_and_keeps_rows(svc, monkeypatch):
    lake = connect(svc, "w1", "lh-a", "Central")
    connect(svc, "w2", "lh-b", "EMEA")
    svc.optimize_registry.activate("lh-b")
    setup.write(lake, svc.optimize_installation, "findings", [{"record_id": "f1", "fingerprint": "fp"}])
    nxt = newer_app(monkeypatch)
    plan = svc.optimize_upgrade_plan("lh-a")
    with pytest.raises(PermissionError, match="Confirm to continue"):
        svc.optimize_upgrade("lh-a")
    with pytest.raises(PermissionError, match=CHANGED_PLAN):
        svc.optimize_upgrade("lh-a", approve=True, confirm="0" * 32)
    assert setup.inspect(lake)["state"] == setup.UPGRADE
    out = svc.optimize_upgrade("lh-a", approve=True, confirm=plan["confirm"])
    assert out["upgraded"] and out["schema_version"] == nxt and out["access"]["write"] and out["sync"] is None
    assert setup.inspect(lake)["state"] == setup.READY
    assert lake.rows("fdopt_findings")["record_id"].to_list() == ["f1"]
    assert lake.columns_of("fdopt_findings")["owner"] == pl.String
    assert any(a == "upgrade" for a in lake.rows("fdopt_audit")["action"].to_list())
    note = svc.optimize_registry.get("lh-a")
    assert note["schema_version"] == nxt and note["access"] == "write" and note["check"]["state"] == setup.READY
    assert svc.optimize_registry.active()["lakehouse_id"] == "lh-b"  # upgrading doesn't switch
    with pytest.raises(ValueError, match=f"already at schema {nxt}"):
        svc.optimize_upgrade("lh-a", approve=True, confirm=plan["confirm"])


def test_upgrade_refuses_a_newer_or_conflicting_lakehouse(svc, monkeypatch):
    connect(svc, "w1", "lh-n", "New")
    newer_app(monkeypatch)
    lake = svc.lake("w1", "lh-n")
    setup.initialize(lake, svc.optimize_installation, approve=True)
    monkeypatch.setattr(schema, "MIGRATIONS", schema.MIGRATIONS[:-1])
    with pytest.raises(ValueError, match="newer Optimize schema"):
        svc.optimize_upgrade("lh-n", approve=True, confirm="x")


def test_discard_drops_only_the_rows_shown_and_only_with_approve(svc):
    connect(svc, "w1", "lh-a", "Central")
    lake = connect(svc, "w2", "lh-b", "EMEA")
    queue(svc, "lh-a", 1)
    queue(svc, "lh-b", 3)
    shown = next(c for c in svc.optimize_status()["connections"] if c["lakehouse_id"] == "lh-b")["pending"]
    with pytest.raises(PermissionError, match="Discards 6 rows waiting to send"):
        svc.optimize_discard_pending("lh-b")
    # A batch queued after the person looked: the confirm no longer names what waits.
    svc.optimize_outbox.add("lh-b", LOCAL_EXECUTIONS, {"rows": [{"execution_id": "late"}]}, "busy", "pending")
    with pytest.raises(PermissionError, match=CHANGED_PENDING):
        svc.optimize_discard_pending("lh-b", approve=True, confirm=shown["confirm"])
    fresh = next(c for c in svc.optimize_status()["connections"] if c["lakehouse_id"] == "lh-b")["pending"]
    before = rows(lake, "fdopt_local_execution")
    out = svc.optimize_discard_pending("lh-b", approve=True, confirm=fresh["confirm"])
    assert out == {"discarded": 4, "rows": 7, "lakehouse_id": "lh-b"}
    assert svc.optimize_outbox.status("lh-b")["pending"] == 0
    assert svc.optimize_outbox.status("lh-a")["pending"] == 1  # another lakehouse's rows stay
    assert rows(lake, "fdopt_local_execution") == before  # the lakehouse itself is untouched
    assert svc.optimize_discard_pending("lh-b", approve=True, confirm="") == {"discarded": 0, "lakehouse_id": "lh-b"}


def test_outbox_discard_by_ids_keeps_the_rest(tmp_path):
    box = Outbox(tmp_path / "o.sqlite")
    for i in range(3):
        box.add("lh", LOCAL_EXECUTIONS, {"rows": [{"execution_id": str(i)}]}, "busy", "pending")
    ids = box.item_ids("lh")
    assert ids == sorted(ids) and len(ids) == 3
    assert box.discard("lh", ids[:2] + ids[:1] + ["not-there"]) == 2
    assert box.item_ids("lh") == ids[2:]
    assert box.status("lh")["dropped"] == 2
    assert box.discard("lh") == 1 and box.item_ids("lh") == []


def test_registry_update_changes_a_note_in_place(tmp_path):
    reg = Registry(tmp_path)
    for lh in ("a", "b", "c"):
        reg.add({"workspace_id": "w", "lakehouse_id": lh, "lakehouse_name": lh.upper()})
    reg.activate("a")
    out = reg.update("b", access="read", schema_version=3, checked_at="t", check={"state": "ready"},
                     lakehouse_name="ignored", workspace_id="ignored")
    assert out["access"] == "read" and out["schema_version"] == 3 and out["check"] == {"state": "ready"}
    assert out["lakehouse_name"] == "B" and out["workspace_id"] == "w"
    assert [c["lakehouse_id"] for c in reg.all()] == ["a", "b", "c"] and reg.active()["lakehouse_id"] == "a"
    with pytest.raises(LookupError):
        reg.update("zz", access="none")
