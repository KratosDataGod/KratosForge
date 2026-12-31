"""A project's checks and a deploy plan for a team's CI pipeline (PB-145, WR-1102).

``fabric-desktop ci check`` runs, on the CI runner, the checks KratosForge already runs before a promote, and
prints one report a pipeline can gate a pull request on:

- the **policy part**, in this process, importing none of the project's Python:
  - **governance**: the project's policies from a pinned policy package (``governance check``), when asked;
  - **deploy plan**: a Fabric Git / fabric-cicd folder read and its ``parameter.yml`` applied for one environment,
    with the offline checks, dependencies and order the deployment preview gives (PB-041), when asked;
- the **code part**, in a child process (``ci_tests``), because both import the pull request's own Python:
  - **save gate**: the metadata project's own rules (``meta.project.validate``), as Save checks them;
  - **tests**: the project's ``tests/test_*.py`` (``meta.testing``), as the promote gate runs them.

``--part policy`` and ``--part code`` run one part each, for two separate required jobs: a child process can still
end its parent on some runners, so only a separate job keeps the policy result out of the code's reach.

By default everything here reads files on the runner only. Nothing signs in, and nothing calls the platform,
Fabric or OneLake: the deploy plan is from the files, so what the target workspace already holds is not compared
and a finding that needs the workspace's items says so instead of failing. The code part runs the pull request's
code: give the job no secrets.

``--compare-workspace`` (stage 2) also compares the deploy plan with the target workspace, signed in as the
**pipeline's own identity**: the token comes from the Azure CLI that the pipeline already signed in (GitHub's
``azure/login`` with OIDC, or an Azure DevOps ``AzureCLI@2`` task with workload identity federation), is held in
memory for this run and never written or printed. KratosForge registers no app and keeps no secret.
``items`` lists the workspace's items (new, already there, only in the workspace); ``definitions`` also reads
each matching item's definition (changed or same). The Fabric client it uses can only send reads: GET, and POST to
an item's getDefinition; anything else is refused before it leaves the runner.

The report's ``status`` is ``passed``, ``failed`` or ``refused`` (it couldn't check), and so is each check's.
``exit_code`` maps them to 0, 1 and 2; any refused check makes the whole run refused, so a broken setup never
reads as green.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import urlsplit

if TYPE_CHECKING:
    import requests

REPORT_VERSION = 1
MAX_MESSAGE = 2000  # characters of one finding's text in the report
MAX_FINDINGS = 500  # per check; the count says how many there were
NO_WORKSPACE_ID = "<target workspace id>"
NO_WORKSPACE_NAME = "<target workspace>"
_GUID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")

# Deploy plan findings that need the target workspace's items, which a plan from files doesn't read.
_NEEDS_WORKSPACE = {"dep.missing"}

COMPARE_MODES = ("items", "definitions")
FABRIC_RESOURCE = "https://api.fabric.microsoft.com"
AZ_SECONDS = 120.0  # wall clock: az asks Entra for a token over the network
_FABRIC_API_HOST = "api.fabric.microsoft.com"
_READ_HOSTS = ("fabric.microsoft.com", "powerbi.com", "analysis.windows.net")  # where Fabric's operations point
_GET_DEFINITION = re.compile(r"/v1/workspaces/[0-9a-fA-F-]{36}/items/[0-9a-fA-F-]{36}/getDefinition")
_TOKEN = re.compile(r"[A-Za-z0-9._~+/=-]+")


class SignInError(RuntimeError):
    """The pipeline's identity couldn't get a Fabric token."""


class WriteRefused(RuntimeError):
    """Something tried to send a request that isn't a read. ci check never writes to Fabric."""


def azure_cli(environ: Mapping[str, str] | None = None) -> str | None:
    """The Azure CLI from PATH's absolute folders only, never the current folder (which the checkout is). On Windows
    it is ``az.cmd``, in a folder that starts with a drive letter; its arguments here are fixed, so cmd.exe reading
    them changes nothing."""
    from .engines.runtimes import DRIVE, trusted_cli

    if sys.platform != "win32":
        return trusted_cli("az", environ)
    env = os.environ if environ is None else environ
    for folder in (env.get("PATH") or "").split(os.pathsep):
        path = os.path.join(folder, "az.cmd")
        if folder and os.path.isabs(folder) and DRIVE.match(folder) and os.path.isfile(path):
            return path
    return None


def pipeline_token(run: Callable[..., Any] = subprocess.run, which: Callable[[], str | None] = azure_cli) -> str:
    """A Fabric token for the identity the pipeline signed the Azure CLI in as. It is returned, never written
    or printed; az's own sign-in belongs to the pipeline, not to KratosForge."""
    az = which()
    if not az:
        raise SignInError("The Azure CLI (az) isn't on this runner, so the pipeline's identity can't be used. Sign "
                          "the job in first, with azure/login (GitHub Actions) or an AzureCLI@2 task (Azure DevOps): "
                          "see docs/ci.md.")
    try:
        done = run([az, "account", "get-access-token", "--resource", FABRIC_RESOURCE, "--query", "accessToken",
                    "--output", "tsv"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=AZ_SECONDS,
                   stdin=subprocess.DEVNULL, check=False)
    except subprocess.TimeoutExpired:
        raise SignInError(f"az didn't give a Fabric token within {AZ_SECONDS:.0f} seconds. Run the job again; if it "
                          "keeps happening, check the runner can reach login.microsoftonline.com.") from None
    except OSError as exc:
        raise SignInError(f"az couldn't be started ({exc.strerror or exc}).") from None
    token = (done.stdout or "").strip()
    if done.returncode or not _TOKEN.fullmatch(token):
        last = next((ln for ln in reversed((done.stderr or "").splitlines()) if ln.strip()), "no message")
        raise SignInError(f"az couldn't get a Fabric token for the pipeline's identity (exit {done.returncode}): "
                          f"{_clip(last)[:500]}. Check the job signs in with azure/login or AzureCLI@2 before this "
                          "step, and that the tenant lets service principals use Fabric APIs.")
    return token


class ReadOnlyFabric:
    """A requests session for ``FabricClient`` that only sends reads: GET to Fabric's hosts, and POST to an
    item's getDefinition on Fabric's API, with no extra query, body or files. Anything else raises before it is sent."""

    def __init__(self, inner: Any):
        self._inner = inner

    def request(self, method: str, url: str, **kwargs: Any) -> Any:
        from .fabric_api import _sent_to

        if "\\" in url or any(ord(c) < 0x21 or ord(c) == 0x7F for c in url):
            raise WriteRefused("ci check only reads from Fabric, so it didn't send to an address with a backslash, "
                               "a space or a control character.")
        parts = urlsplit(url)
        try:  # the host urllib3 will connect to: the standard library can read some URLs as another host
            sent = _sent_to(url)
        except Exception as exc:  # noqa: BLE001  # silent-ok: a URL requests can't prepare is refused, never sent
            raise WriteRefused(f"ci check couldn't read the address {url[:200]!r}, so it didn't send it.") from exc
        verb, host = method.upper(), (sent.host or "").lower().rstrip(".")
        if (sent.auth or parts.username is not None or host != (parts.hostname or "").lower().rstrip(".")
                or sent.scheme != parts.scheme):
            raise WriteRefused(f"ci check only reads from Fabric, so it didn't send {verb} to an address with a user "
                               "name in it, or one it reads two ways.")
        fabric = parts.scheme == "https" and any(host == d or host.endswith("." + d) for d in _READ_HOSTS)
        extra = any(kwargs.get(k) is not None for k in ("params", "json", "data", "files"))
        if fabric and verb == "GET" and not extra:
            return self._inner.request(method, url, **kwargs)
        if (verb == "POST" and parts.scheme == "https" and host == _FABRIC_API_HOST and not parts.query
                and not sent.query and _GET_DEFINITION.fullmatch(sent.path or "") and not extra):
            return self._inner.request(method, url, **kwargs)
        raise WriteRefused(f"ci check only reads from Fabric, so it didn't send {verb} {host}{parts.path[:200]}.")


def fabric_reader(token: Callable[[], str] = pipeline_token, session: Any = None) -> Any:
    """A Fabric client, signed in as the pipeline's identity, that can only read. The token is asked for once,
    when the first request goes, and again only if Fabric refuses it."""
    from . import http_session
    from .fabric_api import FabricClient

    held: list[str] = []

    def first() -> str:
        if not held:
            held.append(token())
        return held[0]

    def fresh() -> str:
        held[:] = [token()]
        return held[0]

    reads_only = cast("requests.Session", ReadOnlyFabric(session or http_session.session()))  # only .request is used
    client = FabricClient(first, session=reads_only, refresh=fresh)
    client.signed_in = lambda: bool(held)  # type: ignore[attr-defined]  # for the report: a token was given
    return client


def _compare_items(items: list[Any], target: Any) -> dict[str, Any]:
    """Line the plan's items up with the workspace's by type and name, without reading definitions."""
    from . import artifacts

    listed = {(str(t.get("type", "")).lower(), str(t.get("displayName", ""))) for t in target.items}
    rows: list[dict[str, Any]] = []
    for i in items:
        state = ("unsupported" if not i.supported else "in_workspace" if (i.item_type.lower(), i.name) in listed
                 else "new")
        rows.append({"type": i.item_type, "name": i.name, "folder": i.folder, "state": state, "files": []})
    source = {(i.item_type.lower(), i.name) for i in items}
    for t in sorted(target.items, key=lambda t: (str(t.get("type", "")), str(t.get("displayName", "")))):
        kind, name = str(t.get("type", "")), str(t.get("displayName", ""))
        if (kind.lower(), name) not in source and artifacts.capability(kind).known:
            rows.append({"type": kind, "name": name, "folder": "", "state": "workspace_only", "files": []})
    counts = {s: sum(r["state"] == s for r in rows) for s in ("new", "in_workspace", "workspace_only", "unsupported")}
    return {"items": rows, "counts": counts, "fingerprint": None}


_STATE_WORDS = {"new": "new", "changed": "changed", "same": "same", "in_workspace": "already in the workspace",
                "workspace_only": "only in the workspace", "unsupported": "not supported", "not_compared": "not compared"}


def _fabric_problem(what: str, exc: Exception, workspace_id: str, mode: str) -> str:
    role = "Contributor" if mode == "definitions" else "Viewer"
    return (f"Couldn't {what} for workspace {workspace_id} as the pipeline's identity: {exc}. Give that identity "
            f"the {role} role on the workspace, and check the tenant lets service principals use Fabric APIs.")


def _clip(text: Any) -> str:
    text = str(text)
    return text if len(text) <= MAX_MESSAGE else text[:MAX_MESSAGE - 1] + "…"


def _check(name: str, status: str, findings: list[dict[str, Any]], summary: str, started: float,
           **extra: Any) -> dict[str, Any]:
    return {"name": name, "status": status, "summary": summary,
            "findings": [{k: _clip(v) if isinstance(v, str) else v for k, v in f.items()} for f in findings[:MAX_FINDINGS]],
            "finding_count": len(findings), "seconds": round(time.monotonic() - started, 2), **extra}


CODE_SECONDS = 3600.0  # the save gate and the whole test run; past it the child is stopped and the check is refused


def _child_result(path: Path) -> dict[str, Any] | None:
    """The child's result, or None when it isn't the shape ci_tests writes."""
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None
    gate = got.get("save_gate") if isinstance(got, dict) else None
    tested = got.get("tests") if isinstance(got, dict) else None
    if not (isinstance(gate, dict) and isinstance(gate.get("errors"), list) and all(isinstance(e, str) for e in gate["errors"])
            and isinstance(gate.get("entities"), int) and _test_result(tested)):
        return None
    return got


def _test_result(got: Any) -> bool:
    """Whether ``got`` is the shape meta.testing.run returns."""
    if not (isinstance(got, dict) and isinstance(got.get("tests"), list) and isinstance(got.get("missing"), list)
            and all(isinstance(m, str) for m in got["missing"])
            and isinstance(got.get("passed"), int) and isinstance(got.get("failed"), int)):
        return False
    return all(isinstance(t, dict) and isinstance(t.get("id"), str) and t.get("status") in ("passed", "failed", "error")
               and isinstance(t.get("message", ""), str) and isinstance(t.get("seconds", 0), (int, float))
               for t in got["tests"])


def code_checks(folder: str | Path, seconds: float = CODE_SECONDS) -> list[dict[str, Any]]:
    """The save gate and the project's tests, in a child process (ci_tests). Both import the project's own Python
    (the save gate checks that each hook and custom step imports), which is the pull request's code, so it never
    runs in this process: it can't end it, change the policy checks or pick the exit code. A child that stops,
    runs out of time or writes no well-formed result gives one refused "code" check."""
    from . import shell
    from .meta import testing

    started = time.monotonic()
    # ignore_cleanup_errors: a process a test left running may still hold the stderr file open on Windows.
    with tempfile.TemporaryDirectory(prefix="kf-ci-", ignore_cleanup_errors=True) as tmp:
        out, err = Path(tmp) / "result.json", Path(tmp) / "stderr.txt"
        # This engine's own package first on the child's path; the child starts in the temp folder, so nothing in
        # the checkout stands in for it. Output goes to files, not pipes: a process a test leaves running would
        # hold a pipe open and keep this waiting past the time limit. Its own process group, so the limit ends
        # every process the tests started (shell.end), not only the child.
        here = str(Path(__file__).resolve().parent.parent)
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in (here, os.environ.get("PYTHONPATH", "")) if p))
        group: dict[str, Any] = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]  # Windows-only
                                  | getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt"
                                 else {"start_new_session": True})
        with err.open("wb") as err_file:
            proc = subprocess.Popen([sys.executable, "-m", "fabric_desktop.ci_tests", str(Path(folder).resolve()),  # noqa: S603 - our own module, no shell
                                     str(out)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err_file,
                                    cwd=tmp, env=env, **group)
            try:
                proc.wait(timeout=max(seconds, 0.1))
            except subprocess.TimeoutExpired:
                shell.end(proc)  # the child and every process its tests started
                return [_check("code", "refused", [{"level": "error", "text": (
                    f"The save gate and the project's tests ran past {seconds:g} seconds and were stopped. Find the slow "
                    "test in the run's log, or split the tests, then push again.")}], "couldn't check", started)]
        done = proc
        got = _child_result(out) if done.returncode == 0 else None
        if got is None:
            tail = err.read_bytes()[-4000:].decode("utf-8", "replace").strip().splitlines()[-1:] or ["no error was printed"]
            return [_check("code", "refused", [{"level": "error", "text": _clip(
                f"The save gate and test run ended without a result (exit {done.returncode}): {tail[0]}")}],
                "couldn't check", started)]
    gate_errors = got["save_gate"]["errors"]
    gate = _check("save_gate", "failed" if gate_errors else "passed", [{"level": "error", "text": e} for e in gate_errors],
                  f"{len(gate_errors)} problems" if gate_errors
                  else f"{got['save_gate']['entities']} entities pass the save gate", started)
    result = got["tests"]
    errors = testing.gate_errors(result)
    summary = f"{result['passed']} passed, {result['failed']} failed" + (
        f", {len(result['missing'])} referenced but missing" if result["missing"] else "")
    if not result["tests"] and not result["missing"]:
        summary = "no tests in tests/test_*.py"
    tests = _check("tests", "failed" if errors else "passed", [{"level": "error", "text": e} for e in errors], summary,
                   started, tests=[{"id": t["id"], "status": t["status"], "seconds": t.get("seconds", 0),
                                    "message": _clip(t.get("message", ""))} for t in result["tests"][:MAX_FINDINGS]])
    return [gate, tests]


def drop_working_folder() -> None:
    """Take the runner's working folder off sys.path (``python -m`` puts it first), so a module in the checkout
    named like one this engine imports later can't stand in for it during the policy checks."""
    cwd = os.getcwd()
    sys.path[:] = [p for p in sys.path if p not in ("", ".", cwd)]


def open_project_without_its_code(folder: str) -> Any:
    """The metadata project, for the policy checks: its files read, its Python never importable. Loading a project
    puts its folder first on sys.path (for transforms/); that comes off again at once."""
    from .meta import Project

    before = list(sys.path)
    try:
        project = Project(folder)
    finally:
        sys.path[:] = [p for p in before if p != folder]
        for mod in [m for m in sys.modules if m == "transforms" or m.startswith("transforms.")]:
            del sys.modules[mod]
    return project


def governance(run: Callable[[], dict[str, Any]], unexcepted: Callable[[dict[str, Any]], list[dict]]) -> dict[str, Any]:
    """``run`` is the governance check from a package (it raises PackageError or LookupError when it can't
    check); ``unexcepted`` picks the Error findings no exception covers, as ``governance check`` does."""
    from .central.policy_package import PackageError

    started = time.monotonic()
    try:
        result = run()
    except (PackageError, LookupError) as exc:
        return _check("governance", "refused", [{"level": "error", "text": str(exc)}], "couldn't check", started)
    errors = unexcepted(result)
    findings = [{"level": "error", "text": f"{f.get('object')}: {f.get('description')}", "rule": f.get("rule_id", "")}
                for f in errors]
    counted = [p for p in result.get("policies", []) if p.get("status") != "excepted"]
    summary = (f"{len(errors)} Error findings no exception covers" if errors
               else f"{len(counted)} policies, no uncovered Error finding")
    return _check("governance", "failed" if errors else "passed", findings, summary, started,
                  pinned=bool(result.get("pinned")), package=_clip(result.get("package_note", "")))


def deploy_plan(repo: str | Path, folder: str, environment: str, workspace_id: str = "",
                workspace_name: str = "", fabric: Any = None, compare: str = "") -> dict[str, Any]:
    """The deploy plan from the files: the items as they'd deploy to ``environment``, the parameters applied,
    the offline checks, dependencies and order. ``workspace_id`` and ``workspace_name`` (from the pipeline's
    own variables) fill ``$workspace`` tokens and let ids in another workspace be told apart. Without an id that
    check, and any that needs the workspace's items, is a note, not a failure.

    With ``compare`` (``items`` or ``definitions``) and a read-only ``fabric`` client, the plan is also compared
    with the workspace: its items are listed and, for ``definitions``, each matching item's definition is read."""
    from . import deploy_preview, deploy_source
    from .fabric_api import FabricError, definition_parts

    started = time.monotonic()
    if workspace_id and not _GUID.fullmatch(workspace_id):
        return _check("deploy_plan", "refused", [{"level": "error", "text": (
            f"--workspace-id isn't a workspace id ({workspace_id[:80]}): check the pipeline variable that sets it, "
            "or leave it out to plan without one.")}], "couldn't plan", started)
    if compare and (compare not in COMPARE_MODES or not workspace_id or fabric is None):
        return _check("deploy_plan", "refused", [{"level": "error", "text": (
            "--compare-workspace needs --workspace-id: the workspace to compare with.")}], "couldn't plan", started)
    if compare:
        try:
            name = str(fabric.get_workspace(workspace_id).get("displayName") or "")
            target = deploy_source.Target(workspace_id, workspace_name or name or workspace_id,
                                          fabric.list_items(workspace_id))
        except (FabricError, SignInError, WriteRefused) as exc:
            return _check("deploy_plan", "refused", [{"level": "error", "text": _fabric_problem(
                "read the workspace", exc, workspace_id, compare)}], "couldn't read the workspace", started)
    else:
        target = deploy_source.Target(workspace_id or NO_WORKSPACE_ID, workspace_name or NO_WORKSPACE_NAME, [])
    try:
        prepared = deploy_source.prepare(repo, folder, environment.strip(), target)
    except deploy_source.SourceError as exc:
        return _check("deploy_plan", "refused", [{"level": "error", "text": str(exc)}], "couldn't read the folder", started)
    items = prepared["items"]
    compared: dict[str, Any] | None = None
    if compare == "definitions":
        try:
            compared = deploy_preview.compare(items, target, lambda item_id: definition_parts(
                fabric.get_item_definition(workspace_id, item_id)))
        except (FabricError, SignInError, WriteRefused) as exc:
            return _check("deploy_plan", "refused", [{"level": "error", "text": _fabric_problem(
                "read an item's definition", exc, workspace_id, compare)}], "couldn't read the workspace", started)
    elif compare == "items":
        compared = _compare_items(items, target)
    deps = deploy_preview.dependencies(items, target)
    offline = set() if compare else _NEEDS_WORKSPACE | (set() if workspace_id else {"dep.other-workspace"})
    dep_findings = []
    for f in deps["findings"]:
        if f["id"] in offline:
            f = f | {"level": "info", "text": f["text"] + " Not checked here: this plan doesn't read the workspace."}
        dep_findings.append(f)
    compare_findings = []
    if compared and compared["counts"].get("not_compared"):
        compare_findings.append({"level": "warning", "id": "compare.not-compared", "text": (
            f"{compared['counts']['not_compared']} items weren't compared with the workspace (a file is missing, or "
            "reading took too long). They're listed with the reason.")})
    rank = {"error": 0, "warning": 1, "info": 2}
    findings = sorted(prepared["findings"] + deploy_preview.checks(items) + dep_findings + compare_findings,
                      key=lambda f: rank[f["level"]])
    errors = sum(f["level"] == "error" for f in findings)
    plan_items = ([{k: r[k] for k in ("name", "type", "folder", "state", "files") if k in r}
                   | ({"reason": r["reason"]} if r.get("reason") else {}) for r in compared["items"]] if compared else
                  [{"name": i.name, "type": i.item_type, "folder": i.folder, "supported": i.supported,
                    **({"reason": i.reason} if i.reason else {})} for i in items])
    plan = {"environment": prepared["environment"], "parameter_file": prepared["parameter_file"],
            "workspace": {"id": workspace_id, "name": target.workspace_name if compare else workspace_name},
            "compared_with_workspace": compare or False, "items": plan_items,
            "order": deploy_preview.order(items, deps["edges"]), "dependencies": deps["edges"],
            "replacements": len(prepared["replacements"])}
    if compared:
        plan |= {"counts": compared["counts"], "fingerprint": compared["fingerprint"]}
    supported = sum(i.supported for i in items)
    if compared:
        seen = ", ".join(f"{n} {_STATE_WORDS[s]}" for s, n in compared["counts"].items() if n)
        tail = f": {seen}" if seen else ""
    else:
        tail = "; not compared with the workspace"
    summary = (f"{supported} items would deploy to {environment.strip()}" + (f", {errors} errors" if errors else "")
               + tail)
    return _check("deploy_plan", "failed" if errors else "passed", findings, summary, started, plan=plan)


def guarded(name: str, run: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """``run()``, or a refused check when it raises something the check itself doesn't handle (a project file
    that can't be read, say): a setup that can't be checked is never reported as a failed check, or as passed."""
    started = time.monotonic()
    try:
        return run()
    except Exception as exc:  # noqa: BLE001  # silent-ok: reported as this check's refusal, with the error named
        return refused(name, exc, started)


def refused(name: str, exc: BaseException, started: float | None = None) -> dict[str, Any]:
    return _check(name, "refused", [{"level": "error", "text": f"{type(exc).__name__}: {exc}"}], "couldn't check",
                  time.monotonic() if started is None else started)


def report(checks: list[dict[str, Any]], project: str = "", signed_in: bool = False) -> dict[str, Any]:
    statuses = {c["status"] for c in checks}
    status = "refused" if "refused" in statuses or not checks else "failed" if "failed" in statuses else "passed"
    return {"report_version": REPORT_VERSION, "status": status, "exit_code": exit_code(status), "project": project,
            "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "checks": checks, "signed_in": signed_in, "wrote_to_fabric": False}


def exit_code(status: str) -> int:
    return {"passed": 0, "failed": 1}.get(status, 2)


def text(rep: dict[str, Any]) -> list[str]:
    """The report as lines for a CI log: one per check, then its findings, errors first."""
    lines = []
    for c in rep["checks"]:
        lines.append(f"{c['status'].upper()}: {c['name'].replace('_', ' ')}: {c['summary']}")
        for f in c["findings"]:
            where = f" ({f['where']})" if f.get("where") else ""
            lines.append(f"  {f.get('level', 'error')}: {' '.join(str(f['text']).split())}{where}")
        if c["finding_count"] > len(c["findings"]):
            lines.append(f"  … and {c['finding_count'] - len(c['findings'])} more in the JSON report")
    who = ("Signed in as the pipeline's identity to read the workspace; nothing wrote to Fabric." if rep["signed_in"]
           else "Nothing signed in or wrote to Fabric.")
    lines.append(f"Result: {rep['status']} (exit {rep['exit_code']}). {who}")
    return lines
