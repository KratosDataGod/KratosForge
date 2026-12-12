"""Deployment preview (PB-041, WR-529): compare with a fake workspace, checks, dependencies, order, and the
read-only deploy_preview call. No Fabric is reached and nothing is written."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from fabric_desktop import audit, deploy_preview as dp, deploy_source as ds, fabric_git, server
from fabric_desktop.deploy_preview_service import DeployPreviewMixin
from fabric_desktop.git.cli import GitError
from fabric_desktop.git.repo import init
from fabric_desktop.git_service import GitMixin

WS = "11111111-2222-3333-4444-555555555555"
DEV_WS = "99999999-2222-3333-4444-555555555555"
LH = "aaaaaaaa-0000-0000-0000-000000000001"
NB_ID = "bbbbbbbb-0000-0000-0000-000000000002"


def nb_text(lakehouse: str = LH, workspace: str = WS, body: str = "print(1)") -> str:
    meta = json.dumps({"dependencies": {"lakehouse": {"default_lakehouse": lakehouse,
                                                      "default_lakehouse_workspace_id": workspace}}}, indent=2)
    return "# Fabric notebook source\n\n# METADATA ********************\n\n" + \
        "\n".join(f"# META {line}" for line in meta.splitlines()) + f"\n\n# CELL ********************\n\n{body}\n"


def item(root: Path, name: str, kind: str, files: dict[str, str], logical: str = "") -> None:
    here = root / f"{name}.{kind}"
    here.mkdir(parents=True)
    (here / ".platform").write_text(json.dumps({"metadata": {"type": kind, "displayName": name},
                                                "config": {"logicalId": logical or f"lid-{name}"}}), encoding="utf-8", newline="\n")
    for rel, text in files.items():
        (here / rel).parent.mkdir(parents=True, exist_ok=True)
        (here / rel).write_text(text, encoding="utf-8", newline="\n")


TARGET_ITEMS = [
    {"id": LH, "type": "Lakehouse", "displayName": "lh_silver"},
    {"id": NB_ID, "type": "Notebook", "displayName": "nb_silver"},
    {"id": "cccccccc-0000-0000-0000-000000000003", "type": "Notebook", "displayName": "nb_scratch"},
    {"id": "dddddddd-0000-0000-0000-000000000004", "type": "SQLEndpoint", "displayName": "lh_silver"},
    {"id": "eeeeeeee-0000-0000-0000-000000000005", "type": "DataPipeline", "displayName": "pl_same"},
]
PIPE = {"properties": {"activities": [{"name": "run", "type": "TridentNotebook",
                                       "typeProperties": {"notebookId": NB_ID, "workspaceId": WS}}]}}


def definitions() -> dict[str, dict[str, bytes]]:
    return {NB_ID: {".platform": b"{}", "notebook-content.py": nb_text(body="print(0)").replace("\n", "\r\n").encode()},
            "eeeeeeee-0000-0000-0000-000000000005": {"pipeline-content.json": json.dumps(PIPE, indent=4).encode()}}


def source(tmp_path: Path) -> Path:
    root = tmp_path / "src"
    item(root, "nb_silver", "Notebook", {"notebook-content.py": nb_text()})
    item(root, "nb_gold", "Notebook", {"notebook-content.py": nb_text()})
    item(root, "pl_same", "DataPipeline", {"pipeline-content.json": json.dumps(PIPE)})
    item(root, "pl_new", "DataPipeline", {"pipeline-content.json": json.dumps(
        {"properties": {"activities": [{"type": "ForEach", "typeProperties": {"activities": [
            {"type": "TridentNotebook", "typeProperties": {"notebookId": "lid-nb_gold", "workspaceId": _ZERO()}}]}}]}})})
    item(root, "fn", "UserDataFunction", {"x.json": "{}"})
    return root


def _ZERO() -> str:
    return "00000000-0000-0000-0000-000000000000"


def run(tmp_path: Path, defs: dict | None = None) -> dict:
    target = ds.Target(WS, "kf_tenant_test", TARGET_ITEMS)
    prepared = ds.prepare(source(tmp_path), "", "TEST", target)
    d = definitions() if defs is None else defs
    return dp.preview(prepared, target, lambda item_id: d[item_id])


def test_states_counts_and_workspace_only_kept(tmp_path):
    out = run(tmp_path)
    states = {(r["type"], r["name"]): r["state"] for r in out["items"]}
    assert states == {("Notebook", "nb_silver"): "changed", ("Notebook", "nb_gold"): "new",
                      ("DataPipeline", "pl_same"): "same", ("DataPipeline", "pl_new"): "new",
                      ("UserDataFunction", "fn"): "unsupported", ("Notebook", "nb_scratch"): "workspace_only",
                      ("Lakehouse", "lh_silver"): "workspace_only"}
    assert out["counts"] == {"new": 2, "changed": 1, "same": 1, "workspace_only": 2, "unsupported": 1, "not_compared": 0}
    scratch = next(r for r in out["items"] if r["name"] == "nb_scratch")
    assert scratch["reason"] == "Stays as it is. Deploying won't remove it."


def test_changed_names_files_and_ignores_line_endings_and_json_layout(tmp_path):
    out = run(tmp_path)
    nb = next(r for r in out["items"] if r["name"] == "nb_silver")
    assert nb["files"] == ["notebook-content.py"]
    diff = nb["diffs"]["notebook-content.py"]
    assert "-print(0)" in diff and "+print(1)" in diff and not any("\r" in line for line in diff)


def test_a_file_only_on_one_side_is_a_change(tmp_path):
    defs = definitions()
    defs[NB_ID] = {**defs[NB_ID], "notebook-content.py": nb_text().encode(), "extra.txt": b"x"}
    nb = next(r for r in run(tmp_path, defs)["items"] if r["name"] == "nb_silver")
    assert nb["state"] == "changed" and nb["files"] == ["extra.txt"]


def test_fingerprint_moves_when_the_workspace_moves(tmp_path):
    a = run(tmp_path)["fingerprint"]
    shutil.rmtree(tmp_path / "src")
    assert run(tmp_path)["fingerprint"] == a
    shutil.rmtree(tmp_path / "src")
    defs = definitions()
    defs[NB_ID] = {"notebook-content.py": b"changed in Fabric"}
    assert run(tmp_path, defs)["fingerprint"] != a


def test_dependencies_and_order(tmp_path):
    out = run(tmp_path)
    assert {"item": "pl_same.DataPipeline", "needs": "nb_silver.Notebook", "kind": "notebook",
            "where": "in the workspace"} in out["dependencies"]
    assert {"item": "pl_new.DataPipeline", "needs": "nb_gold.Notebook", "kind": "notebook",
            "where": "deployed first"} in out["dependencies"]
    assert out["order"].index("nb_gold.Notebook") < out["order"].index("pl_new.DataPipeline")
    assert "fn.UserDataFunction" not in out["order"]
    assert out["ready"] is True and out["errors"] == 0


def test_lakehouse_in_another_workspace_is_an_error(tmp_path):
    root = tmp_path / "s"
    item(root, "nb", "Notebook", {"notebook-content.py": nb_text(workspace=DEV_WS)})
    target = ds.Target(WS, "kf_tenant_test", TARGET_ITEMS)
    out = dp.preview(ds.prepare(root, "", "TEST", target), target, lambda _i: {})
    assert out["ready"] is False
    assert [f["id"] for f in out["findings"] if f["level"] == "error"] == ["dep.other-workspace"]


def test_missing_dependency_and_report_model(tmp_path):
    root = tmp_path / "s"
    item(root, "nb", "Notebook", {"notebook-content.py": nb_text(lakehouse="ffffffff-0000-0000-0000-000000000009")})
    item(root, "rpt", "Report", {"definition.pbir": json.dumps({"datasetReference": {"byPath": {"path": "../sm.SemanticModel"}}})})
    item(root, "rpt2", "Report", {"definition.pbir": json.dumps({"datasetReference": {"byPath": {"path": "../gone.SemanticModel"}}})})
    item(root, "sm", "SemanticModel", {"definition.pbism": "{}"})
    target = ds.Target(WS, "kf_tenant_test", TARGET_ITEMS)
    out = dp.preview(ds.prepare(root, "", "TEST", target), target, lambda _i: {})
    errors = [f for f in out["findings"] if f["level"] == "error"]
    assert sorted(f["id"] for f in errors) == ["dep.missing", "dep.missing"]
    assert any("gone" in f["text"] for f in errors)
    assert out["order"].index("sm.SemanticModel") < out["order"].index("rpt.Report")


def test_checks(tmp_path):
    root = tmp_path / "s"
    item(root, "p", "DataPipeline", {"pipeline-content.json": "{not json"})
    item(root, "n", "Notebook", {"x.ipynb": '{"metadata": {}}',
                                 "notebook-content.py": 'conn = "Server=x;Password=Hunter2Secret!"\nid = "$items.Lakehouse.lh.$sqlendpoint"\n'},
         logical="")
    (root / "n.Notebook" / ".platform").write_text(json.dumps({"metadata": {"type": "Notebook", "displayName": "n"}}), encoding="utf-8", newline="\n")
    target = ds.Target(WS, "kf_tenant_test", [])
    out = dp.preview(ds.prepare(root, "", "TEST", target), target, lambda _i: {})
    ids = {f["id"] for f in out["findings"]}
    assert {"check.json", "check.ipynb", "check.secret", "check.token", "check.logical-id"} <= ids
    assert out["ready"] is False


def test_order_survives_a_cycle():
    a = ds.SourceItem("Notebook", "a", "", "a")
    b = ds.SourceItem("Notebook", "b", "", "b")
    edges = [{"item": "a.Notebook", "needs": "b.Notebook"}, {"item": "b.Notebook", "needs": "a.Notebook"}]
    assert sorted(dp.order([a, b], edges)) == ["a.Notebook", "b.Notebook"]


# ------------------------------------------------------------------ the RPC, read-only


pytestmark_git = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


@pytest.fixture
def git_home(tmp_path, monkeypatch):
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[user]\n\tname = T\n\temail = t@example.com\n[init]\n\tdefaultBranch = main\n", encoding="utf-8", newline="\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


class ReadOnlyFabric:
    """Answers the three reads the preview makes; any other call fails the test."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_workspace(self, ws):
        self.calls.append("get_workspace")
        return {"id": ws, "displayName": "kf_tenant_test"}

    def list_items(self, ws):
        self.calls.append("list_items")
        return TARGET_ITEMS

    def get_item_definition(self, ws, item_id, fmt=None):
        self.calls.append(f"get_item_definition {item_id}")
        parts = definitions()[item_id]
        return {"definition": {"parts": [{"path": p, "payload": base64.b64encode(d).decode(), "payloadType": "InlineBase64"}
                                         for p, d in parts.items()]}}

    def __getattr__(self, name):
        raise AssertionError(f"the preview called {name}")


class Svc(GitMixin, DeployPreviewMixin):
    def __init__(self, root: Path, fabric) -> None:
        self.root = root
        self.fabric = fabric


@pytestmark_git
def test_deploy_preview_reads_only(tmp_path, git_home):
    src = source(tmp_path)
    r = init(src)
    subprocess.run(["git", "-C", str(src), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(src), "commit", "-qm", "x"], check=True, capture_output=True)
    fabric_git.write_link(r.root, "test", {"workspace_id": WS, "workspace_name": "old name", "provider": "GitHub",
                                           "host": "", "owner": "c", "project": "", "repository": "s", "branch": "main",
                                           "folder": ""})
    svc = Svc(tmp_path / "app", ReadOnlyFabric())
    svc.root.mkdir()
    svc.git_open(str(src))
    before = {p: p.read_bytes() for p in src.rglob("*") if p.is_file() and ".git" not in p.parts}
    out = svc.deploy_preview(str(src), "test")
    assert out["workspace"] == {"id": WS, "name": "kf_tenant_test"} and out["environment"] == "TEST"
    assert out["commit"] and out["uncommitted"] is True  # the link file isn't committed
    assert svc.fabric.calls[:2] == ["get_workspace", "list_items"]
    assert sorted(svc.fabric.calls[2:]) == [f"get_item_definition {NB_ID}",
                                            "get_item_definition eeeeeeee-0000-0000-0000-000000000005"]
    assert {p: p.read_bytes() for p in src.rglob("*") if p.is_file() and ".git" not in p.parts} == before


@pytestmark_git
def test_deploy_preview_needs_a_link(tmp_path, git_home):
    src = source(tmp_path)
    init(src)
    svc = Svc(tmp_path / "app", ReadOnlyFabric())
    svc.root.mkdir()
    svc.git_open(str(src))
    with pytest.raises(GitError, match="Link this repository"):
        svc.deploy_preview(str(src), "test")
    with pytest.raises(GitError):
        svc.deploy_preview(str(src), "test", folder="../x")
    assert svc.fabric.calls == []


def test_listed_and_read_only():
    assert "deploy_preview" in server.METHODS
    assert "deploy_preview" in audit.READ_ONLY


def test_definition_reads_have_a_time_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(dp, "DEFINITION_SECONDS", -1.0)
    out = run(tmp_path)
    assert out["counts"]["not_compared"] == 2 and out["ready"] is False
    assert {r["name"] for r in out["items"] if r["state"] == "not_compared"} == {"nb_silver", "pl_same"}


def test_diffs_hide_secrets_and_have_a_total_cap(tmp_path, monkeypatch):
    defs = definitions()
    defs[NB_ID] = {"notebook-content.py": b'conn = "Server=x;Password=OldHunter2Secret!"\n'}
    nb = next(r for r in run(tmp_path, defs)["items"] if r["name"] == "nb_silver")
    text = "\n".join(nb["diffs"]["notebook-content.py"])
    assert "OldHunter2Secret" not in text and "[a secret was here; see Checks]" in text
    shutil.rmtree(tmp_path / "src")
    monkeypatch.setattr(dp, "MAX_TOTAL_DIFF_LINES", 0)
    nb = next(r for r in run(tmp_path)["items"] if r["name"] == "nb_silver")
    assert nb["diffs"]["notebook-content.py"] == ["(diff not shown, because the preview's diffs are already long)"]


def test_an_item_with_a_file_that_cant_be_read_isnt_compared(tmp_path, monkeypatch):
    # With the file missing it would show as changed (nb_silver) or as new with fewer files (nb_gold).
    real = Path.read_bytes

    def read_bytes(self):
        if self.name == "notebook-content.py" and self.parent.name in ("nb_silver.Notebook", "nb_gold.Notebook"):
            raise PermissionError(13, "Permission denied")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    out = run(tmp_path)
    rows = {r["name"]: r for r in out["items"]}
    assert (rows["nb_silver"]["state"], rows["nb_gold"]["state"]) == ("not_compared", "not_compared")
    assert rows["nb_silver"]["files"] == [] and rows["nb_silver"]["diffs"] == {}
    assert "can't be read, so it wasn't compared" in rows["nb_silver"]["reason"]
    assert rows["pl_same"]["state"] == "same"
    assert out["counts"]["not_compared"] == 2
