"""Paired phones as registry clients (MC-004): the companion channel reaches Registry.invoke like
MCP and the local API, with every check those get, plus the rules that keep phones and AI tools
apart and the RUN_SAVED_ITEMS category that only phones can have."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

import pytest

from fabric_desktop.integrations import scope
from fabric_desktop.integrations.audit import IntegrationAudit
from fabric_desktop.integrations.capabilities import register_core
from fabric_desktop.integrations.core import CallContext, Caller, IntegrationError
from fabric_desktop.integrations.permissions import PermissionAuthorizer
from fabric_desktop.integrations.registry import PERMISSIONS, Capability, Registry, schema
from fabric_desktop.integrations.store import IntegrationStore

KEYS = {"monitor": "BAAA", "operational": "BBBB"}


@pytest.fixture(autouse=True)
def no_policy(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ProgramData", str(tmp_path / "programdata"))


def write_policy(tmp_path: Any, data: dict[str, Any]) -> None:
    folder = tmp_path / "programdata" / "FabricDesktop"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "policy.json").write_text(json.dumps(data))


@pytest.fixture
def store(tmp_path: Any) -> IntegrationStore:
    return IntegrationStore(tmp_path / "integrations.sqlite")


def ran(svc: Any, ctx: Any, **args: Any) -> dict[str, Any]:
    return {"ran": args}


class Switch:
    def __init__(self) -> None:
        self.on = True

    def __call__(self) -> bool:
        return self.on


def registry(store: IntegrationStore, switch: Switch) -> Registry:
    reg = Registry(PermissionAuthorizer(store, wait_seconds=0.2, poll=0.02, companion_on=switch))
    register_core(reg)
    reg.register(Capability("companion_list_runs", "Runs", "Runs on this PC.", schema(), schema(extra=True),
                            "READ_METADATA", ran, needs_service=False, companion=True, workspaces=scope.NONE))
    reg.register(Capability("companion_start_saved", "Start an allowed item", "Starts it.",
                            schema({"item_id": {"type": "string"}}), schema(extra=True), "RUN_SAVED_ITEMS", ran,
                            read_only=False, needs_service=False, companion=True, workspaces=scope.NONE))
    reg.register(Capability("ext_run", "Run Python", "Runs code.", schema({"code": {"type": "string"}}), schema(extra=True),
                            "EXECUTE_LOCAL_CODE", ran, read_only=False, approval="always", needs_service=False))
    reg.audit = lambda *a, **kw: None
    return reg


def phone(store: IntegrationStore, grants: tuple[str, ...] = ("READ_METADATA", "RUN_SAVED_ITEMS"),
          days: float = 90) -> dict[str, Any]:
    return store.add_companion("Chris's phone", KEYS, list(grants), time.time() + days * 86400)


def call(reg: Registry, client_id: str, cap_id: str, channel: str = "companion-lan", **args: Any) -> Any:
    return reg.invoke(None, cap_id, args, CallContext(Caller(client_id, channel), timeout=10))


def refused(reg: Registry, client_id: str, cap_id: str, channel: str = "companion-lan", **args: Any) -> IntegrationError:
    with pytest.raises(IntegrationError) as exc:
        call(reg, client_id, cap_id, channel, **args)
    return exc.value


@pytest.fixture
def switch() -> Switch:
    return Switch()


def test_a_phone_calls_what_it_was_given(store: IntegrationStore, switch: Switch) -> None:
    reg, p = registry(store, switch), phone(store)
    assert call(reg, p["id"], "companion_list_runs") == {"ran": {}}
    assert call(reg, p["id"], "companion_start_saved", channel="companion-relay", item_id="nb1") == {"ran": {"item_id": "nb1"}}


def test_a_phone_command_with_no_audit_trail_is_refused(store: IntegrationStore, switch: Switch) -> None:
    reg, p = registry(store, switch), phone(store)
    reg.audit = None
    assert refused(reg, p["id"], "companion_start_saved", item_id="nb1").code == "internal"
    assert call(reg, p["id"], "companion_list_runs") == {"ran": {}}


def test_ai_tools_switch_doesnt_matter_for_phones_but_the_phone_switch_does(store: IntegrationStore, switch: Switch) -> None:
    reg, p = registry(store, switch), phone(store)
    assert store.settings()["enabled"] is False  # AI tools off
    assert call(reg, p["id"], "companion_list_runs")
    switch.on = False
    assert refused(reg, p["id"], "companion_list_runs").code == "integrations_disabled"


def test_no_switch_given_means_phones_are_off(store: IntegrationStore) -> None:
    reg = Registry(PermissionAuthorizer(store))
    reg.register(Capability("companion_list_runs", "Runs", "Runs.", schema(), schema(extra=True), "READ_METADATA", ran,
                            needs_service=False, companion=True, workspaces=scope.NONE))
    p = phone(store)
    with pytest.raises(IntegrationError) as exc:
        call(reg, p["id"], "companion_list_runs")
    assert exc.value.code == "integrations_disabled"


def test_a_switch_that_fails_is_off(store: IntegrationStore) -> None:
    def boom() -> bool:
        raise OSError("can't read")

    reg = Registry(PermissionAuthorizer(store, companion_on=boom))
    reg.register(Capability("companion_list_runs", "Runs", "Runs.", schema(), schema(extra=True), "READ_METADATA", ran,
                            needs_service=False, companion=True, workspaces=scope.NONE))
    with pytest.raises(IntegrationError):
        call(reg, phone(store)["id"], "companion_list_runs")


def test_the_organization_turning_integrations_off_turns_phones_off(tmp_path: Any, store: IntegrationStore,
                                                                     switch: Switch) -> None:
    reg, p = registry(store, switch), phone(store)
    write_policy(tmp_path, {"integrations": False})
    assert refused(reg, p["id"], "companion_list_runs").code == "integrations_disabled"


def test_a_capability_not_marked_for_phones_is_refused_even_if_public(store: IntegrationStore, switch: Switch) -> None:
    reg, p = registry(store, switch), phone(store)
    for cap_id in ("ext_run", "fabric_desktop_list_capabilities"):
        err = refused(reg, p["id"], cap_id, code="print(1)") if cap_id == "ext_run" else refused(reg, p["id"], cap_id)
        assert err.code == "permission_denied" and "phone" in err.message


def test_a_phone_never_gets_more_than_its_two_categories(store: IntegrationStore) -> None:
    with pytest.raises(ValueError, match="EXECUTE_LOCAL_CODE"):
        store.add_companion("p", KEYS, ["READ_METADATA", "EXECUTE_LOCAL_CODE"], time.time() + 60)
    p = phone(store)
    with pytest.raises(ValueError, match="a phone can only be given"):
        store.update_client(p["id"], grants=["READ_DATA"])
    with pytest.raises(ValueError, match="never a token"):
        store.new_token(p["id"])
    with pytest.raises(ValueError, match="needs a name and its keys"):
        store.add_companion("p", {}, ["READ_METADATA"], time.time() + 60)


def test_a_category_not_granted_is_refused(store: IntegrationStore, switch: Switch) -> None:
    reg, p = registry(store, switch), phone(store, grants=("READ_METADATA",))
    err = refused(reg, p["id"], "companion_start_saved", item_id="nb1")
    assert err.code == "permission_denied" and "hasn't been given RUN_SAVED_ITEMS" in err.message


def test_a_phones_id_is_refused_on_every_other_channel(store: IntegrationStore, switch: Switch) -> None:
    store.set_setting("enabled", True)
    reg, p = registry(store, switch), phone(store)
    for channel in ("mcp-stdio", "mcp-http", "api", "test"):
        for cap_id in ("companion_list_runs", "fabric_desktop_list_capabilities"):
            err = refused(reg, p["id"], cap_id, channel=channel)
            assert err.code == "permission_denied" and "only connect through the mobile companion" in err.message


def test_an_ai_tool_is_refused_on_the_companion_channel(store: IntegrationStore, switch: Switch) -> None:
    store.set_setting("enabled", True)
    reg = registry(store, switch)
    tool, _ = store.add_client("Claude Code", "claude-code", grants=["READ_METADATA"])
    err = refused(reg, tool["id"], "companion_list_runs")
    assert err.code == "permission_denied" and "Only a paired phone" in err.message


def test_run_saved_items_is_refused_to_every_ai_tool(store: IntegrationStore, switch: Switch) -> None:
    store.set_setting("enabled", True)
    reg = registry(store, switch)
    tool, _ = store.add_client("Claude Code", "claude-code", grants=["READ_METADATA", "EXECUTE_LOCAL_CODE"])
    err = refused(reg, tool["id"], "companion_start_saved", channel="mcp-stdio", item_id="nb1")
    assert err.code == "permission_denied" and "only for paired phones" in err.message
    # A companion capability that reads (READ_METADATA) stays usable by a tool that has it.
    assert call(reg, tool["id"], "companion_list_runs", channel="mcp-stdio") == {"ran": {}}


def test_run_saved_items_isnt_an_ai_tool_category() -> None:
    assert "RUN_SAVED_ITEMS" not in PERMISSIONS


def test_run_saved_items_capabilities_must_be_for_phones(store: IntegrationStore, switch: Switch) -> None:
    with pytest.raises(ValueError, match="companion=True"):
        Registry().register(Capability("x_start", "Start", "Starts.", schema(), schema(extra=True), "RUN_SAVED_ITEMS",
                                       ran, read_only=False, needs_service=False))


def test_an_expired_or_removed_pairing_is_disconnected(store: IntegrationStore, switch: Switch) -> None:
    reg = registry(store, switch)
    old = phone(store, days=-1)
    err = refused(reg, old["id"], "companion_list_runs")
    assert err.code == "permission_denied" and "disconnected" in err.message
    p = phone(store)
    store.revoke_client(p["id"])
    assert refused(reg, p["id"], "companion_list_runs").code == "permission_denied"
    assert refused(reg, "cp_unknown", "companion_list_runs").code == "permission_denied"


def test_a_limit_on_ai_tools_categories_stops_phone_runs(tmp_path: Any, store: IntegrationStore, switch: Switch) -> None:
    reg, p = registry(store, switch), phone(store)
    write_policy(tmp_path, {"integrations_max_permissions": ["READ_METADATA", "READ_DATA"]})
    assert call(reg, p["id"], "companion_list_runs")
    err = refused(reg, p["id"], "companion_start_saved", item_id="nb1")
    assert err.code == "permission_denied" and "Your organization limits" in err.message
    write_policy(tmp_path, {"integrations_max_permissions": ["READ_DATA"]})
    assert refused(reg, p["id"], "companion_list_runs").code == "permission_denied"


def test_listing_shows_a_phone_only_its_capabilities(store: IntegrationStore, switch: Switch) -> None:
    reg, p = registry(store, switch), phone(store)
    ctx = CallContext(Caller(p["id"], "companion-lan"))
    status = {d["id"]: d["status"] for d in reg.describe(ctx)}
    assert status["companion_list_runs"] == "available" and status["companion_start_saved"] == "available"
    assert status["ext_run"] == "unavailable" and status["fabric_desktop_list_capabilities"] == "unavailable"


def test_audit_lines_carry_the_device_and_the_path(store: IntegrationStore, switch: Switch, tmp_path: Any) -> None:
    reg, p = registry(store, switch), phone(store)
    audit = IntegrationAudit(store, tmp_path / "audit")
    reg.audit = audit.record
    call(reg, p["id"], "companion_list_runs", channel="companion-relay")
    refused(reg, p["id"], "ext_run", code="x")
    rows = audit.recent(10, p["id"])
    assert [(r["channel"], r["client_id"], r["capability"]) for r in rows][::-1] == [
        ("companion-relay", p["id"], "companion_list_runs"), ("companion-lan", p["id"], "ext_run")]


def _older_file(path: Any) -> Any:
    db = sqlite3.connect(path)
    db.execute("pragma journal_mode=wal")  # as an older build left it
    db.executescript("""
        create table settings (key text primary key, value text not null);
        create table clients (id text primary key, name text not null, kind text not null default 'other',
            transport text not null default 'stdio', grants text not null default '[]', auto text not null default '[]',
            workspaces text not null default '[]', token_hash text, created_at real not null, last_used_at real,
            revoked_at real);
        insert into clients (id, name, kind, created_at) values ('cl_old', 'Old tool', 'claude-code', 1);
    """)
    db.commit()
    db.close()
    return path


def test_store_adds_the_new_columns_to_an_older_file(tmp_path: Any) -> None:
    path = _older_file(tmp_path / "old.sqlite")
    st = IntegrationStore(path)
    old = st.client("cl_old")
    assert old is not None and old["device_keys"] == {} and old["expires_at"] is None
    assert st.add_companion("p", KEYS, ["READ_METADATA"], time.time() + 60)["device_keys"] == KEYS
    IntegrationStore(path)  # opening again changes nothing


def test_an_older_build_reads_the_newer_file(store: IntegrationStore) -> None:
    """What an older build does: select * and read only the columns it knows."""
    p = phone(store)
    tool, _ = store.add_client("Claude Code", "claude-code", grants=["READ_METADATA"])
    db = sqlite3.connect(store.path)
    db.row_factory = sqlite3.Row
    rows = {r["id"]: dict(r) for r in db.execute("select * from clients")}
    db.execute("insert into clients (id, name, kind, transport, grants, auto, workspaces, created_at) "
               "values ('cl_x', 'x', 'codex', 'stdio', '[]', '[]', '[]', 2)")
    db.commit()
    db.close()
    assert rows[tool["id"]]["kind"] == "claude-code" and rows[p["id"]]["kind"] == "companion"
    assert rows[p["id"]]["token_hash"] is None  # an older build's token lookup never finds a phone
    assert store.client("cl_x")["device_keys"] == {}  # type: ignore[index]


def test_the_integrations_page_doesnt_list_or_change_phones(tmp_path: Any) -> None:
    from fabric_desktop.service import Service
    svc = Service(root=tmp_path / "data")
    p = phone(svc.integration_store)
    tool = svc.integrations_add_client("Claude Code", "claude-code")["client"]
    assert [c["id"] for c in svc.integrations_status()["clients"]] == [tool["id"]]
    with pytest.raises(LookupError):
        svc.integrations_update_client(p["id"], {"grants": ["READ_METADATA"]})
    with pytest.raises(ValueError):
        svc.integrations_add_client("Fake phone", "companion")



def test_a_column_another_process_adds_mid_migration_isnt_an_error(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The engine and an MCP server can open an older file for the first time together. Here the other
    process adds each new column just after this one looked for it: this one carries on instead of
    failing with "duplicate column name" and leaving the store unopened."""
    from contextlib import contextmanager

    from fabric_desktop import sqlitefile
    from fabric_desktop.integrations import store as store_module
    path = _older_file(tmp_path / "old.sqlite")
    raced: list[str] = []

    class Late:
        def __init__(self, db: sqlite3.Connection):
            self.db = db

        def execute(self, sql: str, *args: Any) -> Any:
            if not sql.startswith("pragma table_info"):
                return self.db.execute(sql, *args)
            rows = self.db.execute(sql, *args).fetchall()
            for _table, column, kind in store_module._ADDED_COLUMNS:
                if column not in raced and column not in {r[1] for r in rows}:
                    raced.append(column)
                    other = sqlite3.connect(path)
                    other.execute(f"alter table clients add column {column} {kind}")
                    other.commit()
                    other.close()
                    break
            return rows

        def __getattr__(self, name: str) -> Any:
            return getattr(self.db, name)

    @contextmanager
    def late_db(self: IntegrationStore) -> Any:
        with sqlitefile.connect(self.path) as db:
            yield Late(db)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(IntegrationStore, "_db", late_db)
        st = IntegrationStore(path)
    assert raced == ["device_keys", "expires_at"]
    assert st.set_aside is None  # opened, not moved aside as unreadable
    assert IntegrationStore(path).client("cl_old")["device_keys"] == {}  # type: ignore[index]
