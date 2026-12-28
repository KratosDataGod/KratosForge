"""Every PC-side OneLake data access passes keep_in_fabric's check: options come only from
onelake.storage_options(token, uri) (which checks the address), or from options_for_checked in a module
that checks each address itself. The notebook kernel's helpers, the SQL page's worker (which uses the
same helpers), the metadata framework that the agent and Run on this PC schedules use, and the file API
are each tried against a kept-in-Fabric workspace here."""

import ast
import json
from pathlib import Path

import pytest

from fabric_desktop import app_settings, keep_in_fabric as kif, lakehouse, onelake
from fabric_desktop.meta.store import OneLakeStore

PACKAGE = Path(__file__).resolve().parents[1] / "fabric_desktop"
WS = "11111111-2222-3333-4444-555555555555"
LH = "22222222-3333-4444-5555-666666666666"

# Modules that may build OneLake options by hand, and why.
OPTIONS_BUILDERS = {
    "onelake.py": "the builder: storage_options checks the address first",
    "fabric_run.py": "the helper published into a Fabric notebook, which runs in Fabric, not on this PC",
}
# Modules that may take options_for_checked, and how each checks every address it opens.
CHECKED_ELSEWHERE = {
    "onelake.py": "storage_options calls it after the check",
    "meta/store.py": "OneLakeStore.uri checks each address it gives, and every read and write opens one from it",
    "meta_service.py": "its source options are used only by meta.engine.read_source_table, which checks the address",
}


def _modules() -> list[tuple[str, ast.AST]]:
    return [(p.relative_to(PACKAGE).as_posix(), ast.parse(p.read_text(encoding="utf-8")))
            for p in sorted(PACKAGE.rglob("*.py"))]


def test_only_onelake_builds_bearer_token_options():
    found = []
    for name, tree in _modules():
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == "bearer_token"
                                                  for k in node.keys):
                if name not in OPTIONS_BUILDERS:
                    found.append(f"{name}:{node.lineno}")
    assert not found, ("OneLake options built outside onelake.storage_options skip the keep-in-Fabric check: "
                       + ", ".join(found))


def test_options_without_an_address_are_used_only_where_each_address_is_checked():
    found = []
    for name, tree in _modules():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                f = node.func
                called = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
                if called == "options_for_checked" and name not in CHECKED_ELSEWHERE:
                    found.append(f"{name}:{node.lineno}")
    assert not found, "options_for_checked used where addresses aren't checked: " + ", ".join(found)


def test_storage_options_always_gets_an_address():
    """A call with only the token would be a TypeError at run time; this finds it before then."""
    found = []
    for name, tree in _modules():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                f = node.func
                called = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
                if called in ("storage_options", "read_storage_options") and len(node.args) + len(node.keywords) < 2:
                    found.append(f"{name}:{node.lineno}")
    assert not found, "storage_options called without the address it's for: " + ", ".join(found)


@pytest.fixture
def kept(tmp_path, monkeypatch):
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    monkeypatch.setattr(app_settings, "user_can_change", lambda path: False)
    monkeypatch.setattr(app_settings, "group_policy_unknown", lambda: frozenset())
    app_settings.policy_path().parent.mkdir(parents=True)
    app_settings.policy_path().write_text(json.dumps({kif.KEY: [WS]}), encoding="utf-8")
    yield tmp_path
    lakehouse.attach(None)


def test_the_notebook_kernels_table_helpers_refuse_a_kept_workspace(kept):
    """The same helpers the kernel process and the SQL page's worker use (lakehouse.attach, then reads
    and writes through the attached lakehouse)."""
    lakehouse.attach(lakehouse.Attached(WS, LH, "Gold", lambda: "tok", kept))
    with pytest.raises(kif.KeptInFabric):
        lakehouse.open_table("dbo.sales")
    with pytest.raises(kif.KeptInFabric):
        lakehouse.table_version("dbo.sales", lakehouse.Attached(WS, LH, "Gold", lambda: "tok", kept))


def test_the_metadata_framework_store_refuses_a_kept_workspace(kept):
    """What the agent and Run on this PC schedules run: every table address comes from OneLakeStore.uri."""
    store = OneLakeStore("dev", WS, {"bronze": LH}, lambda: "tok", kept / "cache")
    with pytest.raises(kif.KeptInFabric):
        store.uri("bronze", "dbo", "sales")
    with pytest.raises(kif.KeptInFabric):
        store.read("bronze", "dbo", "sales")


def test_the_file_api_refuses_a_kept_workspace(kept):
    with pytest.raises(kif.KeptInFabric):
        onelake.FileStore(lambda: "tok").read_bytes(WS, LH, "Files/a.csv")
