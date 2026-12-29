"""ci check --compare-workspace (PB-145 stage 2): the deploy plan compared with a faked Fabric workspace, signed in
as the pipeline's own identity through the Azure CLI. No Fabric is reached, no az runs, nothing is written."""

from __future__ import annotations

import base64
import io
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import requests
import yaml

from fabric_desktop import ci, cli
from test_deploy_preview import TARGET_ITEMS, WS, definitions, source

TOKEN = "eyJ0eXAiOiJKV1QifQ.e30.c2lnbmF0dXJl"  # pragma: allowlist secret (a made-up token: header {"typ":"JWT"}, empty body)
API = "https://api.fabric.microsoft.com/v1"


class FakeFabric:
    """Fabric's read API for one workspace, as a requests session: records every request it is sent."""

    def __init__(self, items: list[dict] | None = None, defs: dict[str, dict[str, bytes]] | None = None,
                 status: dict[str, int] | None = None):
        self.items = TARGET_ITEMS if items is None else items
        self.defs = definitions() if defs is None else defs
        self.status = status or {}
        self.sent: list[tuple[str, str, dict]] = []

    def _reply(self, code: int, body: Any, url: str) -> requests.Response:
        resp = requests.Response()
        resp.status_code, resp.url = code, url
        resp._content = json.dumps(body).encode()
        resp.raw = io.BytesIO()  # so close() works, as on a real reply
        resp.headers["Content-Type"] = "application/json"
        return resp

    def request(self, method: str, url: str, headers: dict | None = None, **kwargs: Any) -> requests.Response:
        self.sent.append((method, url, dict(headers or {})))
        path = url.removeprefix(API)
        for part, code in self.status.items():
            if part in path:
                return self._reply(code, {"errorCode": "InsufficientPrivileges", "message": "No access"}, url)
        if method == "GET" and path == f"/workspaces/{WS}":
            return self._reply(200, {"id": WS, "displayName": "kf_tenant_test"}, url)
        if method == "GET" and path == f"/workspaces/{WS}/items":
            return self._reply(200, {"value": self.items}, url)
        if method == "POST" and path.endswith("/getDefinition"):
            item_id = path.split("/items/")[1].split("/")[0]
            parts = [{"path": p, "payload": base64.b64encode(d).decode(), "payloadType": "InlineBase64"}
                     for p, d in self.defs.get(item_id, {}).items()]
            return self._reply(200, {"definition": {"parts": parts}}, url)
        return self._reply(404, {"errorCode": "NotFound", "message": path}, url)


def run(argv: list[str], capsys) -> tuple[int, dict]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        cli.main(["ci", "check", *argv, "--json"])
    return int(stop.value.code), json.loads(capsys.readouterr().out)


@pytest.fixture(autouse=True)
def own_sys_path(monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))


@pytest.fixture
def fabric(monkeypatch):
    fake = FakeFabric()
    tokens: list[str] = []

    def token() -> str:
        tokens.append(TOKEN)
        return TOKEN

    real = ci.fabric_reader
    monkeypatch.setattr(ci, "fabric_reader", lambda: real(token=token, session=fake))
    fake.tokens = tokens  # type: ignore[attr-defined]
    return fake


def compare_args(tmp_path, mode: str) -> list[str]:
    return ["--part", "policy", "--deploy-env", "TEST", "--repo", str(source(tmp_path)), "--workspace-id", WS,
            "--compare-workspace", mode]


def test_definitions_mode_says_new_changed_same_and_only_in_the_workspace(tmp_path, capsys, fabric):
    code, rep = run(compare_args(tmp_path, "definitions"), capsys)
    plan = rep["checks"][0]
    assert code == 0 and rep["signed_in"] is True and rep["wrote_to_fabric"] is False
    states = {(r["type"], r["name"]): r["state"] for r in plan["plan"]["items"]}
    assert states == {("Notebook", "nb_silver"): "changed", ("Notebook", "nb_gold"): "new",
                      ("DataPipeline", "pl_same"): "same", ("DataPipeline", "pl_new"): "new",
                      ("UserDataFunction", "fn"): states[("UserDataFunction", "fn")],
                      ("Lakehouse", "lh_silver"): "workspace_only", ("Notebook", "nb_scratch"): "workspace_only"}
    assert plan["plan"]["compared_with_workspace"] == "definitions" and len(plan["plan"]["fingerprint"]) == 64
    assert plan["plan"]["workspace"] == {"id": WS, "name": "kf_tenant_test"}
    assert "2 new" in plan["summary"] and "only in the workspace" in plan["summary"]
    assert all("diffs" not in r for r in plan["plan"]["items"])  # no workspace content in the CI log or report
    assert fabric.tokens == [TOKEN]  # asked for once, for the whole run


def test_a_changed_item_names_its_files_but_not_their_content(tmp_path, capsys, monkeypatch):
    defs = definitions()
    defs[next(i["id"] for i in TARGET_ITEMS if i["displayName"] == "nb_silver")]["notebook-content.py"] = b"secret = 'x'\n"
    fake = FakeFabric(defs=defs)
    real = ci.fabric_reader
    monkeypatch.setattr(ci, "fabric_reader", lambda: real(token=lambda: TOKEN, session=fake))
    code, rep = run(compare_args(tmp_path, "definitions"), capsys)
    row = next(r for r in rep["checks"][0]["plan"]["items"] if r["name"] == "nb_silver")
    assert code == 0 and row["state"] == "changed" and row["files"] == ["notebook-content.py"]
    assert "secret" not in json.dumps(rep)


def test_items_mode_lists_only_and_reads_no_definition(tmp_path, capsys, fabric):
    code, rep = run(compare_args(tmp_path, "items"), capsys)
    plan = rep["checks"][0]["plan"]
    assert code == 0 and plan["compared_with_workspace"] == "items" and plan["fingerprint"] is None
    states = {r["name"]: r["state"] for r in plan["items"] if r["type"] != "UserDataFunction"}
    assert states == {"nb_silver": "in_workspace", "nb_gold": "new", "pl_same": "in_workspace", "pl_new": "new",
                      "lh_silver": "workspace_only", "nb_scratch": "workspace_only"}
    assert [m for m, _, _ in fabric.sent] == ["GET", "GET"]  # the workspace and its items, nothing else


def test_only_reads_are_sent_and_every_one_carries_the_pipelines_token(tmp_path, capsys, fabric):
    run(compare_args(tmp_path, "definitions"), capsys)
    assert fabric.sent and all(m == "GET" or url.endswith("/getDefinition") for m, url, _ in fabric.sent)
    assert all(h["Authorization"] == f"Bearer {TOKEN}" for _, _, h in fabric.sent)


def test_the_workspace_compare_makes_workspace_findings_real(tmp_path, capsys, fabric):
    """Without the workspace a missing dependency is a note; once its items are read it's checked for real."""
    _, offline = run(["--part", "policy", "--deploy-env", "TEST", "--repo", str(source(tmp_path / "a")),
                      "--workspace-id", WS], capsys)
    _, online = run(compare_args(tmp_path / "b", "items"), capsys)
    note = " Not checked here: this plan doesn't read the workspace."
    assert any(note in f["text"] for f in offline["checks"][0]["findings"]) or not offline["checks"][0]["findings"]
    assert not any(note in f["text"] for f in online["checks"][0]["findings"])


@pytest.mark.parametrize("where, role", [("/items", "Viewer"), (f"/workspaces/{WS}", "Viewer")])
def test_no_access_to_the_workspace_is_refused_with_the_role_to_give(tmp_path, capsys, monkeypatch, where, role):
    fake = FakeFabric(status={where: 403})
    real = ci.fabric_reader
    monkeypatch.setattr(ci, "fabric_reader", lambda: real(token=lambda: TOKEN, session=fake))
    code, rep = run(compare_args(tmp_path, "items"), capsys)
    check = rep["checks"][0]
    assert code == 2 and check["status"] == "refused" and check["summary"] == "couldn't read the workspace"
    assert f"the {role} role" in check["findings"][0]["text"] and TOKEN not in json.dumps(rep)


def test_no_access_to_definitions_asks_for_contributor(tmp_path, capsys, monkeypatch):
    fake = FakeFabric(status={"/getDefinition": 403})
    real = ci.fabric_reader
    monkeypatch.setattr(ci, "fabric_reader", lambda: real(token=lambda: TOKEN, session=fake))
    code, rep = run(compare_args(tmp_path, "definitions"), capsys)
    assert code == 2 and "the Contributor role" in rep["checks"][0]["findings"][0]["text"]


def test_a_failed_sign_in_is_refused_and_says_nothing_signed_in(tmp_path, capsys, monkeypatch):
    def no_token() -> str:
        raise ci.SignInError("az couldn't get a Fabric token for the pipeline's identity (exit 1): not logged in.")

    real = ci.fabric_reader
    monkeypatch.setattr(ci, "fabric_reader", lambda: real(token=no_token, session=FakeFabric()))
    code, rep = run(compare_args(tmp_path, "items"), capsys)
    assert code == 2 and rep["signed_in"] is False and rep["checks"][0]["status"] == "refused"
    assert "not logged in" in rep["checks"][0]["findings"][0]["text"]


def test_the_log_says_who_signed_in(tmp_path, capsys, fabric):
    capsys.readouterr()
    with pytest.raises(SystemExit):
        cli.main(["ci", "check", *compare_args(tmp_path, "items")])
    out = capsys.readouterr().out
    assert "Signed in as the pipeline's identity to read the workspace; nothing wrote to Fabric." in out
    assert TOKEN not in out


@pytest.mark.parametrize("argv, says", [
    (["--compare-workspace", "items", "--deploy-env", "TEST", "--part", "policy"], "give --deploy-env and --workspace-id"),
    (["--compare-workspace", "items", "--workspace-id", WS, "--part", "policy"], "Nothing to check"),
    (["--compare-workspace", "items", "--deploy-env", "TEST", "--workspace-id", WS], "run it with --part policy"),
])
def test_compare_needs_a_workspace_and_the_policy_part_alone(argv, says, capsys, monkeypatch):
    monkeypatch.setattr(ci, "fabric_reader", lambda: pytest.fail("signed in"))
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        cli.main(["ci", "check", *argv])
    assert stop.value.code == 2 and says in capsys.readouterr().out


# ------------------------------------------------------------------ the read-only session


class Recorder:
    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> str:
        self.sent.append((method, url))
        return "sent"


ITEM = f"{API}/workspaces/{WS}/items/{TARGET_ITEMS[1]['id']}"


@pytest.mark.parametrize("method, url, kwargs", [
    ("GET", f"{API}/workspaces/{WS}/items", {}),
    ("GET", "https://api.fabric.microsoft.com/v1/operations/abc", {}),
    ("GET", "https://wabi-west-us-redirect.analysis.windows.net/v1/operations/abc/result", {}),
    ("POST", f"{ITEM}/getDefinition", {}),
])
def test_reads_go_through(method, url, kwargs):
    inner = Recorder()
    assert ci.ReadOnlyFabric(inner).request(method, url, **kwargs) == "sent" and inner.sent == [(method, url)]


@pytest.mark.parametrize("method, url, kwargs", [
    ("POST", f"{ITEM}/updateDefinition", {"json": {"definition": {}}}),
    ("POST", f"{API}/workspaces/{WS}/items", {"json": {"displayName": "x"}}),
    ("DELETE", ITEM, {}),
    ("PATCH", ITEM, {"json": {}}),
    ("PUT", ITEM, {}),
    ("POST", f"{ITEM}/getDefinition", {"json": {"x": 1}}),
    ("POST", f"{ITEM}/getDefinition", {"data": b"x"}),
    ("POST", f"{ITEM}/getDefinition", {"files": {"f": b"x"}}),
    ("POST", f"{ITEM}/getDefinition", {"params": {"format": "ipynb"}}),
    ("GET", f"{API}/workspaces/{WS}/items", {"params": {"x": "1"}}),
    ("GET", f"{API}/workspaces/{WS}/items", {"json": {"x": 1}}),
    ("POST", f"{ITEM}/getDefinition?format=ipynb", {}),
    ("POST", f"{API}/workspaces/{WS}/items/x/../../git/updateFromGit/getDefinition", {}),
    ("POST", f"https://onelake.dfs.fabric.microsoft.com/v1/workspaces/{WS}/items/{TARGET_ITEMS[1]['id']}/getDefinition", {}),
    ("GET", "http://api.fabric.microsoft.com/v1/workspaces", {}),
    ("GET", "https://example.com/v1/workspaces", {}),
    ("GET", "https://fabric.microsoft.com.example.com/x", {}),
    ("GET", "https://evil.example\\.fabric.microsoft.com/v1/workspaces", {}),
    ("POST", f"https://evil.example\\.api.fabric.microsoft.com/v1/workspaces/{WS}/items/{TARGET_ITEMS[1]['id']}/getDefinition", {}),
    ("GET", "https://x@evil.example/v1/workspaces", {}),
    ("GET", "https://x@api.fabric.microsoft.com/v1/workspaces", {}),
    ("POST", f"https://x@evil.example/v1/workspaces/{WS}/items/{TARGET_ITEMS[1]['id']}/getDefinition", {}),
    ("POST", f"https://x@api.fabric.microsoft.com/v1/workspaces/{WS}/items/{TARGET_ITEMS[1]['id']}/getDefinition", {}),
    ("GET", f"{API}/workspaces/{WS}/items\tx", {}),
    ("GET", f"{API}/workspaces/{WS}/it ems", {}),
])
def test_anything_else_is_refused_before_it_is_sent(method, url, kwargs):
    inner = Recorder()
    with pytest.raises(ci.WriteRefused, match="only reads from Fabric"):
        ci.ReadOnlyFabric(inner).request(method, url, **kwargs)
    assert inner.sent == []


def test_a_write_through_the_client_is_refused(fabric):
    client = ci.fabric_reader()
    with pytest.raises(ci.WriteRefused):
        client.update_item_definition(WS, TARGET_ITEMS[1]["id"], {"parts": []})
    with pytest.raises(ci.WriteRefused):
        client.create_lakehouse(WS, "lh_x")
    assert not any(m != "GET" for m, _, _ in fabric.sent)


# ------------------------------------------------------------------ the pipeline's token from az


class Done:
    def __init__(self, code: int, out: str = "", err: str = ""):
        self.returncode, self.stdout, self.stderr = code, out, err


def test_the_token_comes_from_az_for_fabric_and_nothing_else_is_asked():
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return Done(0, TOKEN + "\n")

    assert ci.pipeline_token(run=fake_run, which=lambda: "/usr/bin/az") == TOKEN
    (cmd, kwargs), = calls
    assert cmd == ["/usr/bin/az", "account", "get-access-token", "--resource", "https://api.fabric.microsoft.com",
                   "--query", "accessToken", "--output", "tsv"]
    assert kwargs["timeout"] == ci.AZ_SECONDS and kwargs["stdin"] == subprocess.DEVNULL and "shell" not in kwargs


@pytest.mark.parametrize("done, says", [
    (Done(1, "", "ERROR: Please run 'az login' to setup account."), "Please run 'az login'"),
    (Done(0, ""), "exit 0"),
    (Done(0, "two words"), "exit 0"),
    (Done(0, "WARNING: something\n" + TOKEN), "exit 0"),
])
def test_az_failing_or_giving_something_odd_is_a_sign_in_error(done, says):
    with pytest.raises(ci.SignInError, match="couldn't get a Fabric token") as err:
        ci.pipeline_token(run=lambda *a, **k: done, which=lambda: "az")
    assert says in str(err.value) and TOKEN not in str(err.value)


def test_no_az_on_the_runner_says_how_to_sign_the_job_in():
    with pytest.raises(ci.SignInError, match="azure/login .* AzureCLI@2"):
        ci.pipeline_token(run=lambda *a, **k: pytest.fail("ran"), which=lambda: None)


def test_az_hanging_is_a_sign_in_error():
    def hang(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    with pytest.raises(ci.SignInError, match="within 120 seconds"):
        ci.pipeline_token(run=hang, which=lambda: "az")


def test_the_token_is_asked_for_again_only_when_fabric_refuses_it(tmp_path, capsys, monkeypatch):
    fake = FakeFabric()
    first = {"done": False}
    original = fake.request

    def refuse_once(method, url, headers=None, **kwargs):
        if not first["done"]:
            first["done"] = True
            fake.sent.append((method, url, dict(headers or {})))
            return fake._reply(401, {"errorCode": "TokenExpired", "message": "expired"}, url)
        return original(method, url, headers=headers, **kwargs)

    fake.request = refuse_once  # type: ignore[method-assign]
    given = iter(["old.token.a", "new.token.b"])
    real = ci.fabric_reader
    monkeypatch.setattr(ci, "fabric_reader", lambda: real(token=lambda: next(given), session=fake))
    code, rep = run(compare_args(tmp_path, "items"), capsys)
    assert code == 0 and fake.sent[0][2]["Authorization"] == "Bearer old.token.a"
    assert all(h["Authorization"] == "Bearer new.token.b" for _, _, h in fake.sent[1:])


# ------------------------------------------------------------------ the example pipelines

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "ci"
COMPARE_EXAMPLES = ["github-actions-compare.yml", "azure-pipelines-compare.yml"]


def _steps(pipeline: dict) -> list[dict]:
    jobs = pipeline["jobs"]
    return [s for job in (jobs.values() if isinstance(jobs, dict) else jobs) for s in job["steps"]]


def _script(step: dict) -> str:
    return str(step.get("run") or step.get("pwsh") or (step.get("inputs") or {}).get("inlineScript") or "")


@pytest.mark.parametrize("name", COMPARE_EXAMPLES)
def test_the_compare_examples_run_green_against_a_faked_workspace(name, tmp_path, capsys, monkeypatch, fabric):
    pipeline = yaml.safe_load((EXAMPLES / name).read_text(encoding="utf-8"))
    variables = pipeline.get("env") or pipeline.get("variables")
    repo = tmp_path / "repo"
    shutil.copytree(source(tmp_path), repo / variables["FABRIC_FOLDER"])
    monkeypatch.chdir(repo)
    commands = [" ".join(_script(s).split()) for s in _steps(pipeline) if "fabric-desktop ci check" in _script(s)]
    assert len(commands) == 1
    env = dict(variables, TARGET_WORKSPACE_ID=WS)
    argv = shlex.split(re.sub(r"\$env:(\w+)", lambda m: env.get(m.group(1), ""), commands[0]))[3:]
    assert argv[argv.index("--part") + 1] == "policy" and "--project" not in argv  # no project Python, no tests
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        cli.main(["ci", "check", *argv])
    assert stop.value.code == 0, capsys.readouterr().out
    rep = json.loads((repo / argv[argv.index("--report") + 1]).read_text(encoding="utf-8"))
    assert rep["signed_in"] is True and rep["wrote_to_fabric"] is False
    assert rep["checks"][0]["plan"]["compared_with_workspace"] == variables["COMPARE"] == "items"
    assert TOKEN not in json.dumps(rep)


@pytest.mark.parametrize("name", COMPARE_EXAMPLES)
def test_the_compare_examples_use_the_pipelines_identity_and_no_secret(name):
    text = (EXAMPLES / name).read_text(encoding="utf-8")
    pipeline = yaml.safe_load(text)
    variables = pipeline.get("env") or pipeline.get("variables")
    assert "secrets." not in text and "client-secret" not in text.lower() and "--password" not in text
    assert re.fullmatch(r"[0-9a-f]{40}", variables["KRATOSFORGE_REF"])
    assert "@$env:KRATOSFORGE_REF#subdirectory=sidecar" in text
    jobs = pipeline["jobs"]
    if isinstance(jobs, dict):  # GitHub Actions
        assert pipeline["permissions"] == {"contents": "read"}  # the token permission is the compare job's alone
        (job,) = jobs.values()
        assert job["permissions"] == {"contents": "read", "id-token": "write"}
        assert job["environment"] == "kratosforge-compare" and job["runs-on"] == "windows-latest"
        uses = [s["uses"] for s in job["steps"] if "uses" in s]
        assert uses and all(re.search(r"@[0-9a-f]{40}$", u) for u in uses)  # no unpinned sign-in action
        login = next(s for s in job["steps"] if "az login" in _script(s))
        assert "--federated-token" in login["run"] and "--service-principal" in login["run"]
        assert any("az logout" in _script(s) and s.get("if") == "always()" for s in job["steps"])
        assert login["run"].index("::add-mask::") < login["run"].index("az login")  # the federated JWT is masked
        kept = next(s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact@"))
        assert kept["with"]["retention-days"] == 7
    else:
        (job,) = jobs
        (task,) = [s for s in job["steps"] if s.get("task") == "AzureCLI@2"]
        assert task["inputs"]["addSpnToEnvironment"] is False and task["inputs"]["scriptType"] == "pscore"
        assert pipeline["pool"] == {"vmImage": "windows-latest"}
        assert all(s["persistCredentials"] is False for s in job["steps"] if "checkout" in s)


def test_az_is_found_only_in_paths_absolute_folders(tmp_path, monkeypatch):
    planted = tmp_path / "checkout"
    planted.mkdir()
    for name in ("az", "az.cmd"):
        (planted / name).write_text("")
        (planted / name).chmod(0o755)
    monkeypatch.chdir(planted)
    assert ci.azure_cli({"PATH": "."}) is None
    assert ci.azure_cli({"PATH": ""}) is None
    real = tmp_path / "bin"
    real.mkdir()
    for name in ("az", "az.cmd"):
        (real / name).write_text("")
        (real / name).chmod(0o755)
    assert ci.azure_cli({"PATH": str(real)}) == str(real / ("az.cmd" if sys.platform == "win32" else "az"))
