"""Deployment preview: compare a prepared source with a workspace, check it, and order it (PB-041, WR-529).

``deploy_source.prepare`` gives the items as they'd deploy (parameters applied). This module lines them up
with the target workspace's items and their definitions, read by the caller through ``get_definition``,
and says per item what a deploy would do: New, Changed (with which files), Same, Only in the workspace or
Not supported. It also runs offline checks on the files that would be sent and finds dependencies from the
items' own metadata. It never writes to Fabric: the only Fabric calls are the reads the caller passes in.
An item only in the workspace is always kept; a deploy never removes it.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import time
from collections.abc import Callable
from typing import Any

from . import artifacts
from .deploy_source import SourceItem, Target, _f
from .git import secrets

MAX_DIFF_LINES = 400  # per file
MAX_TOTAL_DIFF_LINES = 20000  # per preview; later files say their diff wasn't shown
DEFINITION_SECONDS = 300.0  # reading the workspace's definitions; items left are "not compared"
_GUID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")
_META_LAKEHOUSE = re.compile(r'"default_lakehouse"\s*:\s*"([^"]*)"')
_META_LAKEHOUSE_WS = re.compile(r'"default_lakehouse_workspace_id"\s*:\s*"([^"]*)"')
_ZERO = "00000000-0000-0000-0000-000000000000"

GetDefinition = Callable[[str], dict[str, bytes]]  # target item id -> its definition parts


def _norm(path: str, data: bytes) -> bytes:
    """A part as compared: JSON by its value, text without line-ending or BOM differences."""
    if b"\0" in data[:8000]:
        return data
    text = data.decode("utf-8-sig", "replace").replace("\r\n", "\n")
    if path.lower().endswith(".json"):
        try:
            return json.dumps(json.loads(text), sort_keys=True, ensure_ascii=False).encode("utf-8")
        except (ValueError, RecursionError):
            pass
    return text.rstrip("\n").encode("utf-8")


def _diff(path: str, old: bytes | None, new: bytes | None) -> list[str]:
    def lines(data: bytes | None) -> list[str]:
        if data is None or b"\0" in data[:8000]:
            return []
        text = data.decode("utf-8-sig", "replace").replace("\r\n", "\n")
        if path.lower().endswith(".json"):
            try:
                text = json.dumps(json.loads(text), indent=2, sort_keys=True, ensure_ascii=False)
            except (ValueError, RecursionError):
                pass
        hidden = {f["line"] for f in secrets.scan_text(text) if f.get("line")}
        return ["[a secret was here; see Checks]" if n in hidden else line
                for n, line in enumerate(text.splitlines(), 1)]
    out = list(difflib.unified_diff(lines(old), lines(new), "workspace", "source", n=2, lineterm=""))
    return out[:MAX_DIFF_LINES] + ([f"… {len(out) - MAX_DIFF_LINES} more lines"] if len(out) > MAX_DIFF_LINES else [])


def _key(item_type: str, name: str) -> tuple[str, str]:
    return (item_type.lower(), name)


def compare(items: list[SourceItem], target: Target, get_definition: GetDefinition) -> dict[str, Any]:
    """Per item: ``{type, name, state, files, diffs, reason, target_id}``, plus the counts and a fingerprint
    of what was read, so a deploy can refuse a preview that's out of date."""
    by_key = {_key(str(t.get("type", "")), str(t.get("displayName", ""))): t for t in target.items}
    rows: list[dict[str, Any]] = []
    digest = hashlib.sha256(target.workspace_id.encode())
    diff_left = MAX_TOTAL_DIFF_LINES
    deadline = time.monotonic() + DEFINITION_SECONDS
    for item in items:
        row: dict[str, Any] = {"type": item.item_type, "name": item.name, "folder": item.folder, "files": [],
                               "diffs": {}, "reason": item.reason, "target_id": None}
        found = by_key.get(_key(item.item_type, item.name))
        if found:
            row["target_id"] = found.get("id")
        if not item.supported:
            row["state"] = "unsupported"
        elif not item.complete:
            row["state"] = "not_compared"   # with a file missing it would look new or changed
        elif not found:
            row["state"] = "new"
            row["files"] = sorted(item.files)
        elif time.monotonic() > deadline:
            row["state"] = "not_compared"
            row["reason"] = "Reading the workspace's definitions took too long, so this item wasn't compared. Preview again, or pick a smaller folder."
        else:
            parts = {p: d for p, d in get_definition(str(found["id"])).items() if p != ".platform"}
            changed = sorted(p for p in set(parts) | set(item.files)
                             if p not in parts or p not in item.files or _norm(p, parts[p]) != _norm(p, item.files[p]))
            row["state"] = "changed" if changed else "same"
            row["files"] = changed
            for p in changed:
                lines = _diff(p, parts.get(p), item.files.get(p)) if diff_left > 0 else ["(diff not shown, because the preview's diffs are already long)"]
                diff_left -= len(lines)
                row["diffs"][p] = lines
            for p in sorted(parts):
                digest.update(p.encode() + b"\0" + hashlib.sha256(parts[p]).digest())
        for p in sorted(item.files):
            digest.update(f"{item.item_type}/{item.name}/{p}".encode() + b"\0" + hashlib.sha256(item.files[p]).digest())
        rows.append(row)
    source_keys = {_key(i.item_type, i.name) for i in items}
    for t in sorted(target.items, key=lambda t: (str(t.get("type", "")), str(t.get("displayName", "")))):
        kind, name = str(t.get("type", "")), str(t.get("displayName", ""))
        if _key(kind, name) in source_keys or not artifacts.capability(kind).known:
            continue  # types KratosForge doesn't know (such as SQL endpoints Fabric makes itself) aren't listed
        rows.append({"type": kind, "name": name, "folder": "", "files": [], "diffs": {}, "target_id": t.get("id"),
                     "state": "workspace_only", "reason": "Stays as it is. Deploying won't remove it."})
        digest.update(f"ws/{kind}/{name}/{t.get('id')}".encode())
    counts = {s: sum(1 for r in rows if r["state"] == s) for s in ("new", "changed", "same", "workspace_only", "unsupported", "not_compared")}
    return {"items": rows, "counts": counts, "fingerprint": digest.hexdigest()}


# ------------------------------------------------------------------ dependencies


def dependencies(items: list[SourceItem], target: Target) -> dict[str, Any]:
    """Edges found in the items' own metadata: ``{edges: [{item, needs, kind, where}], findings}``. A notebook's
    default lakehouse and a pipeline's notebooks by id; a report's semantic model by path. An id in another
    workspace, or one that's in neither the source nor the target, is an error."""
    target_ids = {str(t.get("id", "")).lower(): t for t in target.items}
    source_by_logical = {i.logical_id.lower(): i for i in items if i.logical_id}
    source_by_folder = {i.folder.rsplit("/", 1)[-1]: i for i in items}
    edges: list[dict[str, str]] = []
    findings: list[dict[str, str]] = []
    ws = target.workspace_id.lower()

    def by_id(item: SourceItem, needed: str, workspace: str | None, kind: str, where: str) -> None:
        needed_l = needed.lower()
        if workspace and workspace.lower() not in (ws, _ZERO) and _GUID.fullmatch(workspace):
            findings.append(_f("dep.other-workspace", "error",
                               f"{item.name} points at a {kind} in another workspace ({workspace}).",
                               "Add a parameter.yml rule that sets it for this environment.", where))
            return
        if needed_l in target_ids:
            t = target_ids[needed_l]
            edges.append({"item": f"{item.name}.{item.item_type}", "needs": f"{t.get('displayName')}.{t.get('type')}",
                          "kind": kind, "where": "in the workspace"})
        elif needed_l in source_by_logical:
            s = source_by_logical[needed_l]
            edges.append({"item": f"{item.name}.{item.item_type}", "needs": f"{s.name}.{s.item_type}",
                          "kind": kind, "where": "deployed first"})
        elif _GUID.fullmatch(needed) and needed_l != _ZERO:
            findings.append(_f("dep.missing", "error",
                               f"{item.name} needs a {kind} ({needed}) that's neither in the source nor in {target.workspace_name}.",
                               "Add it to the source, or set its id with a parameter.yml rule.", where))

    for item in items:
        if not item.supported:
            continue
        for rel, raw in item.files.items():
            where = f"{item.folder}/{rel}"
            text = raw.decode("utf-8", "replace") if b"\0" not in raw[:8000] else ""
            if item.item_type == "Notebook" and rel.startswith("notebook-content"):
                lh = _META_LAKEHOUSE.search(text)
                if lh and lh.group(1):
                    wsm = _META_LAKEHOUSE_WS.search(text)
                    by_id(item, lh.group(1), wsm.group(1) if wsm else None, "lakehouse", where)
            elif item.item_type == "DataPipeline" and rel.endswith(".json"):
                try:
                    doc = json.loads(text)
                except (ValueError, RecursionError):
                    continue
                for act in _activities(doc):
                    raw_props = act.get("typeProperties")
                    props: dict[str, Any] = raw_props if isinstance(raw_props, dict) else {}
                    nb = props.get("notebookId")
                    if isinstance(nb, str) and nb:
                        wid = props.get("workspaceId")
                        by_id(item, nb, wid if isinstance(wid, str) else None, "notebook", where)
            elif item.item_type == "Report" and rel == "definition.pbir":
                try:
                    pbir = json.loads(text)
                except (ValueError, RecursionError):
                    continue
                ref = pbir.get("datasetReference") if isinstance(pbir, dict) else None
                by_path = ref.get("byPath") if isinstance(ref, dict) else None
                path = by_path.get("path") if isinstance(by_path, dict) else None
                if isinstance(path, str) and path:
                    folder = path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
                    model = source_by_folder.get(folder)
                    name = folder.rsplit(".", 1)[0]
                    in_target = _key("SemanticModel", name) in {_key(str(t.get("type", "")), str(t.get("displayName", "")))
                                                                for t in target.items}
                    if model:
                        edges.append({"item": f"{item.name}.Report", "needs": f"{model.name}.{model.item_type}",
                                      "kind": "semantic model", "where": "deployed first"})
                    elif in_target:
                        edges.append({"item": f"{item.name}.Report", "needs": f"{name}.SemanticModel",
                                      "kind": "semantic model", "where": "in the workspace"})
                    else:
                        findings.append(_f("dep.missing", "error", f"{item.name} needs the semantic model {name}, which "
                                           f"is neither in the source nor in {target.workspace_name}.",
                                           "Add the model's folder to the source.", where))
    return {"edges": edges, "findings": findings}


def _activities(doc: Any) -> list[dict[str, Any]]:
    """Every activity in a pipeline, including those inside ForEach, If and Until."""
    out: list[dict[str, Any]] = []
    stack = [doc]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("activities", "ifTrueActivities", "ifFalseActivities", "defaultActivities") and isinstance(v, list):
                    out.extend(a for a in v if isinstance(a, dict))
                if isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(node, list):
            stack.extend(node)
    return out


def order(items: list[SourceItem], edges: list[dict[str, str]]) -> list[str]:
    """The source items in the order a deploy would send them: what an item needs goes first."""
    names = [f"{i.name}.{i.item_type}" for i in items if i.supported]
    needs: dict[str, set[str]] = {n: set() for n in names}
    for e in edges:
        if e["item"] in needs and e["needs"] in needs and e["needs"] != e["item"]:
            needs[e["item"]].add(e["needs"])
    out: list[str] = []
    done: set[str] = set()
    while len(out) < len(names):
        ready = sorted(n for n in names if n not in done and needs[n] <= done)
        if not ready:  # a cycle: keep the rest in name order, which deploy will report
            ready = sorted(n for n in names if n not in done)[:1]
        for n in ready:
            out.append(n)
            done.add(n)
    return out


# ------------------------------------------------------------------ checks


def checks(items: list[SourceItem]) -> list[dict[str, str]]:
    """Offline checks on the files that would be sent: JSON that doesn't parse, ``.ipynb`` that isn't a
    notebook, secrets after parameters, and tokens or placeholders left in. Errors block deploy."""
    out: list[dict[str, str]] = []
    for item in items:
        if not item.supported:
            continue
        if not item.logical_id:
            out.append(_f("check.logical-id", "warning", f"{item.name}'s .platform has no logicalId.",
                          "Commit it from Fabric Git, which writes one.", f"{item.folder}/.platform"))
        for rel, raw in sorted(item.files.items()):
            where = f"{item.folder}/{rel}"
            low = rel.lower()
            if low.endswith((".json", ".ipynb", ".pbir", ".pbism")):
                try:
                    doc = json.loads(raw.decode("utf-8-sig"))
                except (UnicodeDecodeError, ValueError, RecursionError) as exc:
                    out.append(_f("check.json", "error", f"This file isn't valid JSON ({str(exc)[:120]}).",
                                  "Fix the file, then preview again.", where))
                    continue
                if low.endswith(".ipynb") and not (isinstance(doc, dict) and isinstance(doc.get("cells"), list)):
                    out.append(_f("check.ipynb", "error", "This notebook file has no cells.",
                                  "Save the notebook again from Fabric or KratosForge.", where))
            for found in secrets.scan_file(where, raw):
                line = found.get("line")
                out.append(_f("check.secret", "warning", f"A {found['kind'].lower()} is in {item.name}.",
                              "Use a Fabric connection or a variable library instead.",
                              f"{where}:{line}" if line else where))
            if b"<id of " in raw:
                continue  # an item deployed in the same run; its id comes at deploy
            text = raw.decode("utf-8", "replace") if b"\0" not in raw[:8000] else ""
            left = re.search(r"\$(?:workspace|items)\.[\w.$-]+", text)
            if left:
                out.append(_f("check.token", "warning", f"{left.group(0)} is still in the file after parameters.",
                              "Check the replace value in parameter.yml.", where))
    return out


def preview(prepared: dict[str, Any], target: Target, get_definition: GetDefinition) -> dict[str, Any]:
    """The whole preview from ``deploy_source.prepare``'s result: items, counts, checks, replacements,
    dependencies, the deploy order and a fingerprint. Errors anywhere mean deploy would refuse."""
    items: list[SourceItem] = prepared["items"]
    compared = compare(items, target, get_definition)
    deps = dependencies(items, target)
    rank = {"error": 0, "warning": 1, "info": 2}
    findings = sorted(prepared["findings"] + checks(items) + deps["findings"], key=lambda f: rank[f["level"]])
    return {"workspace": {"id": target.workspace_id, "name": target.workspace_name},
            "environment": prepared["environment"], "parameter_file": prepared["parameter_file"],
            "items": compared["items"], "counts": compared["counts"], "fingerprint": compared["fingerprint"],
            "replacements": prepared["replacements"], "dependencies": deps["edges"],
            "order": order(items, deps["edges"]), "findings": findings,
            "errors": sum(1 for f in findings if f["level"] == "error"),
            "ready": not any(f["level"] == "error" for f in findings) and not compared["counts"]["not_compared"]}
