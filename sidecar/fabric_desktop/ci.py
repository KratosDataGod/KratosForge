"""A project's checks and a deploy plan for a team's CI pipeline (PB-145, WR-1102).

``fabric-desktop ci check`` runs, on the CI runner, the checks KratosForge already runs before a promote, and
prints one report a pipeline can gate a pull request on:

- **save gate**: the metadata project's own rules (``meta.project.validate``), as Save checks them;
- **tests**: the project's ``tests/test_*.py`` (``meta.testing``), as the promote gate runs them;
- **governance**: the project's policies from a pinned policy package (``governance check``), when asked;
- **deploy plan**: a Fabric Git / fabric-cicd folder read and its ``parameter.yml`` applied for one environment,
  with the offline checks, dependencies and order the deployment preview gives (PB-041), when asked.

Everything here reads files on the runner only. Nothing signs in, and nothing calls the platform, Fabric or
OneLake: the deploy plan is from the files, so what the target workspace already holds is not compared and a
finding that needs the workspace's items says so instead of failing. The tests are the project's own Python,
run as the promote gate runs them, so the job runs the pull request's code: give it no secrets.

The report's ``status`` is ``passed``, ``failed`` or ``refused`` (it couldn't check), and so is each check's.
``exit_code`` maps them to 0, 1 and 2; any refused check makes the whole run refused, so a broken setup never
reads as green.
"""

from __future__ import annotations

import datetime as dt
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPORT_VERSION = 1
MAX_MESSAGE = 2000  # characters of one finding's text in the report
MAX_FINDINGS = 500  # per check; the count says how many there were
NO_WORKSPACE_ID = "<target workspace id>"
NO_WORKSPACE_NAME = "<target workspace>"
_GUID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")

# Deploy plan findings that need the target workspace's items, which a plan from files doesn't read.
_NEEDS_WORKSPACE = {"dep.missing"}


def _clip(text: Any) -> str:
    text = str(text)
    return text if len(text) <= MAX_MESSAGE else text[:MAX_MESSAGE - 1] + "…"


def _check(name: str, status: str, findings: list[dict[str, Any]], summary: str, started: float,
           **extra: Any) -> dict[str, Any]:
    return {"name": name, "status": status, "summary": summary,
            "findings": [{k: _clip(v) if isinstance(v, str) else v for k, v in f.items()} for f in findings[:MAX_FINDINGS]],
            "finding_count": len(findings), "seconds": round(time.monotonic() - started, 2), **extra}


def save_gate(project: Any) -> dict[str, Any]:
    from .meta.project import validate

    started = time.monotonic()
    errors = validate(project)
    findings = [{"level": "error", "text": e} for e in errors]
    return _check("save_gate", "failed" if errors else "passed", findings,
                  f"{len(errors)} problems" if errors else f"{len(project.entities)} entities pass the save gate", started)


def tests(project: Any) -> dict[str, Any]:
    from .meta import testing

    started = time.monotonic()
    result = testing.run(project)
    errors = testing.gate_errors(result)
    findings = [{"level": "error", "text": e} for e in errors]
    summary = f"{result['passed']} passed, {result['failed']} failed" + (
        f", {len(result['missing'])} referenced but missing" if result["missing"] else "")
    if not result["tests"] and not result["missing"]:
        summary = "no tests in tests/test_*.py"
    return _check("tests", "failed" if errors else "passed", findings, summary, started,
                  tests=[{k: t[k] for k in ("id", "status", "seconds")} | {"message": _clip(t["message"])}
                         for t in result["tests"][:MAX_FINDINGS]])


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
                workspace_name: str = "") -> dict[str, Any]:
    """The deploy plan from the files: the items as they'd deploy to ``environment``, the parameters applied,
    the offline checks, dependencies and order. ``workspace_id`` and ``workspace_name`` (from the pipeline's
    own variables; nothing reads Fabric) fill ``$workspace`` tokens and let ids in another workspace be told
    apart. Without an id that check, and any that needs the workspace's items, is a note, not a failure."""
    from . import deploy_preview, deploy_source

    started = time.monotonic()
    if workspace_id and not _GUID.fullmatch(workspace_id):
        return _check("deploy_plan", "refused", [{"level": "error", "text": (
            f"--workspace-id isn't a workspace id ({workspace_id[:80]}): check the pipeline variable that sets it, "
            "or leave it out to plan without one.")}], "couldn't plan", started)
    target = deploy_source.Target(workspace_id or NO_WORKSPACE_ID, workspace_name or NO_WORKSPACE_NAME, [])
    try:
        prepared = deploy_source.prepare(repo, folder, environment.strip(), target)
    except deploy_source.SourceError as exc:
        return _check("deploy_plan", "refused", [{"level": "error", "text": str(exc)}], "couldn't read the folder", started)
    items = prepared["items"]
    deps = deploy_preview.dependencies(items, target)
    offline = _NEEDS_WORKSPACE | (set() if workspace_id else {"dep.other-workspace"})
    dep_findings = []
    for f in deps["findings"]:
        if f["id"] in offline:
            f = f | {"level": "info", "text": f["text"] + " Not checked here: this plan doesn't read the workspace."}
        dep_findings.append(f)
    rank = {"error": 0, "warning": 1, "info": 2}
    findings = sorted(prepared["findings"] + deploy_preview.checks(items) + dep_findings, key=lambda f: rank[f["level"]])
    errors = sum(f["level"] == "error" for f in findings)
    plan = {"environment": prepared["environment"], "parameter_file": prepared["parameter_file"],
            "workspace": {"id": workspace_id, "name": workspace_name},
            "compared_with_workspace": False,
            "items": [{"name": i.name, "type": i.item_type, "folder": i.folder, "supported": i.supported,
                       **({"reason": i.reason} if i.reason else {})} for i in items],
            "order": deploy_preview.order(items, deps["edges"]), "dependencies": deps["edges"],
            "replacements": len(prepared["replacements"])}
    supported = sum(i.supported for i in items)
    summary = (f"{supported} items would deploy to {environment.strip()}" + (f", {errors} errors" if errors else "")
               + "; not compared with the workspace")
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


def report(checks: list[dict[str, Any]], project: str = "") -> dict[str, Any]:
    statuses = {c["status"] for c in checks}
    status = "refused" if "refused" in statuses or not checks else "failed" if "failed" in statuses else "passed"
    return {"report_version": REPORT_VERSION, "status": status, "exit_code": exit_code(status), "project": project,
            "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "checks": checks, "signed_in": False, "wrote_to_fabric": False}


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
    lines.append(f"Result: {rep['status']} (exit {rep['exit_code']}). Nothing signed in or wrote to Fabric.")
    return lines
