"""Preflight for a Fabric App (WR-772): the problems Microsoft documents as deploy failures, found before deploy.

``check(manifest, folder)`` is deterministic and reads only: the manifest, and (when a project folder is
given) the app's TypeScript sources, its package.json and the size of its built site. It runs no program
and calls nothing. Each finding has an ``id``, a ``level`` (error blocks deploy, warning and info don't),
what it found and the fix, in plain words. Where a fact isn't known (the workspace's kind until the person
picks one) the finding says it can't be verified; it is never taken as a pass.

The rules come from docs/app-studio/program/knowledge-base.md, which names each one's source.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from . import manifest as mf

MAX_SOURCE_FILES = 5000
MAX_SOURCE_BYTES = 1_000_000
STATIC_LIMIT = 100 * 1024 * 1024  # the static site's zip may be at most 100 MB
SKIP_DIRS = {"node_modules", ".git", "dist", "build", ".rayfin", ".vite", "coverage"}
# @text() or @text({...}) with no max: NVARCHAR(MAX) on SQL Server, which breaks the GraphQL API
_TEXT = re.compile(r"@text\(\s*(\{[^)]{0,500}\})?\s*\)")  # bounded: a file of unclosed @text({ stays fast
_MAX = re.compile(r"\bmax\s*:")
_ALL_SIGNED_IN = re.compile(r"@authenticated\(\s*['\"]\*['\"]\s*\)")
_ANONYMOUS = re.compile(r"@(?:anonymous\(|role\(\s*['\"]anonymous['\"])")
_MANY_TO_MANY = re.compile(r"@manyToMany\b")


def _f(fid: str, level: str, text: str, fix: str, where: str = "") -> dict[str, str]:
    return {"id": fid, "level": level, "text": text, "fix": fix, "where": where}


def _manifest_rules(m: dict[str, Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    kind = m["workspace_kind"]
    db, fn, st, host, auth = m["database"], m["functions"], m["storage"], m["hosting"], m["auth"]
    public = host["enabled"] and host["access"] == "public"
    if kind == "unknown":
        out.append(_f("workspace.unknown", "info", "The workspace isn't chosen yet, so the Pro and capacity limits can't be verified.",
                      "Pick the workspace the app deploys to."))
    if kind == "pro":
        for on, what, fid in ((fn["enabled"], "Functions", "pro.functions"), (st["enabled"], "File storage", "pro.storage"),
                              (public, "A public site", "pro.public")):
            if on:
                out.append(_f(fid, "error", f"{what} isn't available in a Power BI Pro workspace.",
                              "Turn it off, or deploy to a workspace on Fabric capacity or trial."))
        if db["kind"] == "app-database" and db["dialect"] == "mssql":
            out.append(_f("pro.dialect", "error", "A Pro workspace's app database is PostgreSQL (up to 1 GB), not SQL Server.",
                          "Set the data dialect to postgresql."))
    if kind == "capacity" and db["kind"] == "app-database" and db["dialect"] == "postgresql":
        out.append(_f("capacity.dialect", "warning", "On Fabric capacity the app database is SQL database in Fabric (mssql).",
                      "Set the data dialect to mssql."))
    if db["kind"] == "app-database" and db["dialect"] is None:
        out.append(_f("data.dialect", "error", "The data service is on but has no dialect, so deploy fails.",
                      "Set the dialect: mssql on Fabric capacity, postgresql on Pro."))
    if st["enabled"] and db["kind"] != "app-database":
        out.append(_f("storage.needs-data", "error", "File storage needs the data service.", "Turn on the data service, or turn storage off."))
    if fn["enabled"] and fn["identity"] != "application":
        out.append(_f("functions.identity", "error", "Functions must run with the application identity (auth.type: application).",
                      "Set the functions' identity to application."))
    if not auth["enabled"]:
        out.append(_f("auth.off", "error", "Deploying to Fabric needs sign-in on.", "Turn sign-in on."))
    elif not auth["fabric_sso"]:
        out.append(_f("auth.no-fabric", "error", "A deployed app signs people in with Fabric only. Email sign-in works only on this PC.",
                      "Turn Fabric sign-in on."))
    if auth["enabled"] and not any(u.startswith(("http://localhost", "http://127.0.0.1")) for u in auth["redirect_uris"]):
        out.append(_f("auth.no-local-redirect", "warning", "No localhost address is allowed for sign-in, so signing in while running on this PC fails.",
                      "Add the local address (for example http://localhost:5173) to the allowed redirect addresses."))
    for s in m["sources"]:
        if s["type"] == "fabric-semanticmodel" and s["identity"] != "delegated":
            out.append(_f("source.model-identity", "error", f"{s['name']}: semantic models are read as each signed-in person only.",
                          "Set its identity to delegated.", s["name"]))
        if s["identity"] == "application" and set(s["operations"]) & {"create", "update", "delete"}:
            out.append(_f("source.app-writes", "warning", f"{s['name']}: writes go in as the app's identity (its owner), not the person using the app.",
                          "Use delegated identity if each person's own permissions should apply.", s["name"]))
    if m["audience"] in ("external", "customer", "partner"):
        out.append(_f("audience.external", "info", "People outside the organization need the tenant to allow it, which this check can't see.",
                      "Run the external access check before deploying."))
    if m["audience"] == "public" and not public:
        out.append(_f("audience.public-protected", "warning", "The audience is public but the site needs sign-in.",
                      "Make the site public, or change the audience."))
    if public:
        out.append(_f("hosting.public", "info", "Anyone with the address can open the site. Data stays behind sign-in unless an entity allows anonymous access.",
                      "Keep it if the app is meant for the public."))
    return out


def _sources_in(root: Path) -> list[Path]:
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(filenames):
            if name.endswith((".ts", ".tsx")) and not name.endswith(".d.ts"):
                path = Path(dirpath) / name
                if not path.is_symlink():
                    found.append(path)
                if len(found) >= MAX_SOURCE_FILES:
                    return found
    return found


def _size(folder: Path) -> int:
    total = 0
    for dirpath, _, filenames in os.walk(folder, followlinks=False):
        for name in filenames:
            path = Path(dirpath) / name
            if not path.is_symlink():
                total += path.stat().st_size
    return total


def _project_rules(m: dict[str, Any], root: Path, static_folder: str | None) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if any(part.lower().startswith("onedrive") for part in root.parts):
        out.append(_f("folder.onedrive", "error", "The project is in a OneDrive folder, which Fabric App tools don't support.",
                      "Move the project to a folder outside OneDrive, such as C:\\Users\\<you>\\source."))
    any_anonymous = False
    for path in _sources_in(root):
        try:
            if path.stat().st_size > MAX_SOURCE_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = path.relative_to(root).as_posix()
        for match in _TEXT.finditer(text):
            if not _MAX.search(match.group(1) or ""):
                line = text.count("\n", 0, match.start()) + 1
                out.append(_f("data.text-no-max", "error", "A text field has no max length, which breaks the app's data API on SQL Server.",
                              "Give it a max, for example @text({ max: 200 }).", f"{rel}:{line}"))
        if _ALL_SIGNED_IN.search(text):
            out.append(_f("data.all-signed-in", "warning", "Every signed-in person can read and change this table.",
                          "Limit the operations, or use roles, if not everyone should change it.", rel))
        if _MANY_TO_MANY.search(text):
            out.append(_f("data.many-to-many", "error", "Many-to-many relationships aren't supported.",
                          "Use a join entity with two one-to-many relationships.", rel))
        any_anonymous = any_anonymous or bool(_ANONYMOUS.search(text))
    if any_anonymous:
        if m["workspace_kind"] == "pro":
            out.append(_f("pro.anonymous", "error", "Anonymous data access isn't available in a Power BI Pro workspace.",
                          "Remove the anonymous role, or deploy to Fabric capacity."))
        out.append(_f("data.anonymous", "warning",
                      "Some data is open to people who aren't signed in. The tenant setting \"Anonymous data access for Fabric Apps\" must allow it, or deploy fails with ANONYMOUS_DATA_ACCESS_BLOCKED_BY_TENANT_ADMIN.",
                      "Ask a Fabric admin to allow it for the app's owner, or remove the anonymous role."))
    if static_folder and "\0" not in static_folder and m["hosting"]["enabled"]:
        site = (root / static_folder).resolve()
        if site.is_relative_to(root.resolve()) and site.is_dir() and _size(site) > STATIC_LIMIT:
            out.append(_f("hosting.too-large", "warning", "The built site is over 100 MB before compression, so its zip may pass the 100 MB limit.",
                          "Leave out source maps and large files, or keep big files in the app's storage.", static_folder))
    pkg = root / "package.json"
    if pkg.is_file() and not pkg.is_symlink() and pkg.stat().st_size <= MAX_SOURCE_BYTES:
        try:
            data = json.loads(pkg.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError, RecursionError):
            data = None
        deps = {}
        if isinstance(data, dict):
            for key in ("dependencies", "devDependencies"):
                if isinstance(data.get(key), dict):
                    deps.update(data[key])
        cli = deps.get("@microsoft/rayfin-cli")
        if isinstance(cli, str) and re.match(r"^[\^~>=v ]*1\.", cli):
            out.append(_f("cli.v1", "info", "The project uses Rayfin 1.x. Rayfin 2 changes the client API, so upgrading needs code changes.",
                          "Stay on 1.x, or follow Microsoft's Rayfin 2 upgrade guide.", "package.json"))
    return out


def check(manifest: dict[str, Any], folder: str | Path | None = None, static_folder: str | None = None) -> dict[str, Any]:
    """``{ready, findings}``: ready is False when any finding is an error. ``folder`` adds the project's own
    checks; ``static_folder`` is the built site's folder relative to it (rayfin.yml's staticHosting path/folder)."""
    problems = mf.validate(manifest)
    if problems:
        raise mf.ManifestError(problems)
    findings = _manifest_rules(manifest)
    if folder is not None:
        root = Path(folder)
        if not root.is_absolute() or not root.is_dir():
            raise ValueError("Pick the folder that holds the app.")
        findings += _project_rules(manifest, root, static_folder)
    order = {"error": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: order[f["level"]])
    return {"ready": not any(f["level"] == "error" for f in findings), "findings": findings}
