"""App Studio > Fabric App (Preview, WR-775): the engine methods behind the Fabric App view.

The person picks a Microsoft Fabric App project folder (a Rayfin project) on this PC. ``fabricapps_open``
reads its settings into a manifest and runs preflight; it runs no program and changes nothing. Running
the project's own Rayfin CLI needs the folder trusted first (``fabricapps_trust``), because the CLI comes
with the project. Then ``fabricapps_tools`` reports Node, Git and Rayfin and the sign-in status,
``fabricapps_install`` installs the project's packages with scripts off, ``fabricapps_login`` opens
Rayfin's own sign-in, and ``fabricapps_dry_run`` asks the CLI what a deploy to one workspace would do,
deploying nothing. Approved by Chris's card tap 2026-12-04 03:44Z (screen, install, sign-in, dry runs on
the test workspace). Install and sign-in are reached only from a click in the app: no MCP capability or
other automated path calls them (tests/test_fabricapps_service.py).
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from .fabricapps import manifest as mf
from .fabricapps import builder, preflight, rayfin_cli, tools

# rayfin_project needs PyYAML, an optional package that the engine doesn't load at start
# (test_startup_imports, test_optional_packages): it is imported where a project is read.

METHODS = {"fabricapps_open", "fabricapps_trust", "fabricapps_tools", "fabricapps_install", "fabricapps_login",
           "fabricapps_workspaces", "fabricapps_dry_run", "fabricapps_app_tools", "fabricapps_get_app_tools", "fabricapps_apps", "fabricapps_create_app",
           "fabricapps_deploy"}
# Reads only: not audited (audit.READ_ONLY)
READ_ONLY = {"fabricapps_open", "fabricapps_tools", "fabricapps_workspaces", "fabricapps_app_tools", "fabricapps_apps"}

# Deploy goes only to these workspaces, by exact name, until Chris widens it: Prod actions fail closed, and a
# workspace this PC never marked Prod isn't known to be safe. Every other workspace is refused before anything runs.
DEPLOY_WORKSPACES = ("kf_tenant_test",)
DRY_RUN_MINUTES = 30  # a deploy needs a dry run of the same app and workspace this recent
_DRY_RUNS_LOCK = threading.Lock()


def _folder(folder: Any) -> Path:
    if not isinstance(folder, str) or not folder.strip():
        raise ValueError("Pick the folder that holds the app (the one with a rayfin folder in it).")
    root = Path(folder.strip())
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("Pick the folder that holds the app (the one with a rayfin folder in it).")
    return root


class FabricAppsMixin:

    def _fabricapps_trust_store(self) -> rayfin_cli.TrustStore:
        # The folders the person trusted, and the apps KratosForge made itself (builder.made).
        return builder.MadeOrTrusted(Path(self.root) / "appstudio" / "trusted-projects.json", Path(self.root))  # type: ignore[attr-defined]

    def _fabricapps_tools_root(self) -> Path:
        return Path(self.root) / "app-tools"  # type: ignore[attr-defined]

    def _fabricapps_cli(self, folder: Any) -> rayfin_cli.RayfinCli:
        troot = self._fabricapps_tools_root()
        node = tools.node_exe(troot)
        return rayfin_cli.RayfinCli(_folder(folder), self._fabricapps_trust_store(), node=str(node) if node else None,
                                    no_git=troot / "no-git" / "git.exe")

    def fabricapps_app_tools(self) -> dict[str, Any]:
        """Whether KratosForge's own Node.js and Rayfin CLI are here (WR-777). Reads only."""
        return {**tools.status(self._fabricapps_tools_root()), "node_version": tools.NODE_VERSION, "cli_version": tools.CLI_VERSION}

    def fabricapps_apps(self) -> dict[str, Any]:
        """The starting points and the apps KratosForge made and keeps. Reads only."""
        return {"templates": [{"id": k, **v} for k, v in builder.TEMPLATES.items()],
                "apps": builder.listing(Path(self.root)), "tools": tools.status(self._fabricapps_tools_root())}  # type: ignore[attr-defined]

    def fabricapps_create_app(self, name: str, template: str) -> dict[str, Any]:
        """Make a new app from a starting point with KratosForge's own Rayfin CLI, pin its lockfile, and install
        exactly that with scripts off. Nothing changes in Fabric. Only a click in the app calls this."""
        data = Path(self.root)  # type: ignore[attr-defined]
        made = builder.create(data, self._fabricapps_tools_root(), name, template)
        try:
            self._fabricapps_cli(made["folder"]).install()
        except rayfin_cli.CliError as exc:
            return {**made, "installed": False, "problem": str(exc)}
        return {**made, "installed": True, "problem": None}

    def fabricapps_get_app_tools(self) -> dict[str, Any]:
        """Get Node.js (pinned, checksum checked before unpacking) and the Rayfin CLI (pinned lockfile, scripts off)
        into this PC's app tools folder. Only a click in the app calls this; nothing updates them later."""
        from . import http_session

        root = self._fabricapps_tools_root()
        node = tools.download_node(root, http_session.session())
        if not tools.status(root)["rayfin"]:
            tools.install_cli(root, str(node))
        return self.fabricapps_app_tools()

    def fabricapps_open(self, folder: str, workspace_kind: str = "unknown") -> dict[str, Any]:
        """The app's settings, what couldn't be read, and preflight for ``workspace_kind``. Reads only."""
        root = _folder(folder)
        if workspace_kind not in mf.WORKSPACE_KINDS:
            raise ValueError("Choose where the app deploys.")
        from .fabricapps import rayfin_project

        got = rayfin_project.read_project(root)
        got["manifest"]["workspace_kind"] = workspace_kind
        checked = preflight.check(got["manifest"], root, got["static_folder"])
        return {"folder": str(root), "manifest": got["manifest"], "import_findings": got["findings"],
                "files": got["files"], "preflight": checked, "trusted": self._fabricapps_trust_store().trusted(root),
                "cli_installed": (root / rayfin_cli.CLI_PACKAGE / "package.json").is_file()}

    def fabricapps_trust(self, folder: str) -> dict[str, Any]:
        """Trust the folder to run its own Rayfin CLI. Asked for in the app with a confirmation."""
        root = _folder(folder)
        from .fabricapps import rayfin_project

        rayfin_project.read_project(root)  # only a readable Rayfin project can be trusted
        self._fabricapps_trust_store().trust(root)
        return {"trusted": True}

    def fabricapps_tools(self, folder: str) -> dict[str, Any]:
        """Node, Git and the project's Rayfin CLI versions, and whether Rayfin is signed in (trusted projects only)."""
        cli = self._fabricapps_cli(folder)
        out: dict[str, Any] = {"versions": cli.versions(), "signed_in": None, "identity": None, "problem": None}
        if self._fabricapps_trust_store().trusted(cli.root) and out["versions"]["rayfin"]:
            try:
                out.update(cli.login_status())
            except rayfin_cli.CliError as exc:
                out["problem"] = str(exc)
        return out

    def fabricapps_install(self, folder: str) -> dict[str, Any]:
        return self._fabricapps_cli(folder).install()

    def fabricapps_login(self, folder: str) -> dict[str, Any]:
        return self._fabricapps_cli(folder).login()

    def fabricapps_workspaces(self) -> dict[str, Any]:
        """Workspaces the person can see, each with the kind preflight needs: on a capacity, or not (Pro)."""
        rows = self.list_workspaces()  # type: ignore[attr-defined]
        out = []
        for w in rows:
            if not isinstance(w, dict) or w.get("type") not in (None, "Workspace"):
                continue
            out.append({"id": w.get("id"), "name": w.get("displayName") or "",
                        "kind": "capacity" if w.get("capacityId") else "pro"})
        out.sort(key=lambda r: str(r["name"]).lower())
        return {"workspaces": out, "deploy_workspaces": list(DEPLOY_WORKSPACES)}

    def fabricapps_dry_run(self, folder: str, workspace_id: str) -> dict[str, Any]:
        """``rayfin up --dry-run``: what a deploy to the workspace would do. Deploys nothing. A dry run that
        finished is remembered here, in memory, for DRY_RUN_MINUTES: fabricapps_deploy needs one."""
        cli = self._fabricapps_cli(folder)
        got = cli.dry_run(workspace_id)
        with _DRY_RUNS_LOCK:
            self._fabricapps_dry_runs()[_dry_run_key(cli.root, workspace_id)] = time.monotonic()
        return got

    def _fabricapps_dry_runs(self) -> dict[tuple[str, str], float]:
        runs = self.__dict__.get("_fabricapps_dry_run_at")
        if runs is None:
            runs = self.__dict__.setdefault("_fabricapps_dry_run_at", {})
        return runs

    def fabricapps_deploy(self, folder: str, workspace_id: str, confirm_name: str = "") -> dict[str, Any]:
        """Deploy the app with its Rayfin CLI (``rayfin up``) to one workspace, after the person typed that
        workspace's name exactly, and only after a dry run of the same app and workspace. Fails closed: only the
        workspaces in DEPLOY_WORKSPACES, and never one marked Prod. Without the typed name nothing runs and
        ``needs_confirm`` comes back with the name to type."""
        cli = self._fabricapps_cli(folder)
        found = next((w for w in self.fabricapps_workspaces()["workspaces"] if str(w.get("id") or "").lower() == str(workspace_id or "").lower()), None)
        if found is None:
            raise rayfin_cli.CliError("That workspace isn't one you can see. Pick it again.")
        name = str(found["name"])
        if self._prod_marked(found["id"]):  # type: ignore[attr-defined]
            raise rayfin_cli.CliError(f"{name} is marked Prod. App Studio doesn't deploy to Prod, so use your release process instead.")
        if name not in DEPLOY_WORKSPACES:
            allowed = " or ".join(DEPLOY_WORKSPACES)
            raise rayfin_cli.CliError(f"In this Preview, App Studio deploys only to {allowed}. Nothing was deployed to "
                                      f"{name}. Pick {allowed} to deploy, or use your release process.")
        with _DRY_RUNS_LOCK:
            at = self._fabricapps_dry_runs().get(_dry_run_key(cli.root, found["id"]))
        if at is None or time.monotonic() - at > DRY_RUN_MINUTES * 60:
            raise rayfin_cli.CliError(f"Run a dry run for {name} first (in the last {DRY_RUN_MINUTES} minutes), so you see what the deploy will do.")
        if not name or confirm_name != name:
            return {"needs_confirm": True, "confirm_text": name, "done": False}
        got = cli.deploy(found["id"])
        return {**got, "needs_confirm": False, "confirm_text": name, "done": True, "workspace": name}


def _dry_run_key(root: Any, workspace_id: Any) -> tuple[str, str]:
    return str(root).lower(), str(workspace_id or "").lower()
