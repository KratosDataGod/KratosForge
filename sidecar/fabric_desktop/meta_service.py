"""UI actions for the metadata framework, mixed into ``Service``."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import tomllib
from contextlib import AbstractContextManager, ExitStack, contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

import polars as pl

from . import audit, delta_profile, duties, jsonfile, lakehouse, risk, sealed_settings
from .meta import keys as keys_mod
from .meta import change_impact, lineage, lineage_push, openlineage, release, rename_fix
from .meta import mesh
from .meta import freshness as freshness_mod
from .meta import Engine, GateError, Layer, LocalStore, OneLakeStore, Project, impact, promote
from .meta.engine import RunResult
from .errors import NotSetUp
from .leases import Backend, Leases, LocalBackend, OneLakeBackend, lease_timeout, onelake_table_lease, table_key
from .onelake import options_for_checked
from .publish import WRITER
from .meta.project import (DEFAULT_RETENTION_DAYS, ENVIRONMENTS, entity_name_problem, prod_name, prod_typed, spec_shape_problem, validate,
                           with_delta_choice)
from .meta import diff as diff_mod
from .meta import snapshot
from .meta.promote import promote_checks, releases, rollback
from .meta.store import LANDING_LAKEHOUSE, META_LAKEHOUSE, Store, ran_on
from .meta.templates import TEMPLATES, describe, entity_text, init_project
from .redact import describe as describe_error
from .jsonfile import read_object, write_bytes, write_json, write_text
from . import known_folders, trees

_log = logging.getLogger(__name__)


def _statement(operation: str) -> str:
    """The statement a cell ran, as a refusal names it: "zorder" is only the audit's word for OPTIMIZE ... ZORDER BY."""
    return "OPTIMIZE with ZORDER BY" if operation == "zorder" else operation.upper()


_seal_failed: list[bool] = []  # the warning that settings.json couldn't be sealed was logged


def _json_rows(df: pl.DataFrame, limit: int) -> list[dict[str, Any]]:
    return json.loads(df.head(limit).write_json())


def _preview(store: Any, lakehouse: str, schema: str, table: str, limit: int) -> dict[str, Any] | None:
    """The first ``limit`` rows and the row count from the Delta log: only those rows are read,
    however large the table (HD-033). None when there's no table."""
    lf = store.scan(lakehouse, schema, table)
    if lf is None:
        return None
    df = lf.head(limit).collect()
    return {"columns": df.columns, "rows": json.loads(df.write_json()), "total": store.count(lakehouse, schema, table)}


def _env_workspaces(cfg: dict[str, Any]) -> set[str]:
    """The workspaces an environment's lakehouses live in: its own and each designation's."""
    ids = {cfg.get("workspace_id") or ""} | {(w or {}).get("id") or "" for w in (cfg.get("workspaces") or {}).values()}
    return ids - {""}


def _clashes(envs: dict[str, dict[str, Any]]) -> list[tuple[str, str, str]]:
    """Every pair of environments that name the same workspace, as (first, second, workspace)."""
    spaces = {env: _env_workspaces(envs.get(env, {})) for env in ENVIRONMENTS}
    return [(a, b, ws) for i, a in enumerate(ENVIRONMENTS) for b in ENVIRONMENTS[i + 1:]
            for ws in sorted(spaces[a] & spaces[b])]


def shared_workspaces(envs: dict[str, dict[str, Any]], before: dict[str, dict[str, Any]] | None = None) -> list[str]:
    """Why these environments can't be saved or used: two of them name the same workspace, so a run
    in one would write the other's tables (LH_Meta, LH_Bronze, ... have the same names in each).
    With ``before``, only clashes it didn't already have, so a file that shares a workspace can be
    fixed one environment at a time."""
    old = set(_clashes(before)) if before is not None else set()
    return [f"{a.title()} and {b.title()} both use workspace {ws}. Each environment needs its own "
            "workspace, or a run in one writes the other's tables." for a, b, ws in _clashes(envs) if (a, b, ws) not in old]


def _toml(v: Any) -> str:
    """A TOML value; tables are written inline: { ingest = { id = "...", name = "..." } }."""
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {_toml(x)}" for k, x in v.items()) + " }" if v else "{}"
    if isinstance(v, list):
        return "[" + ", ".join(_toml(x) for x in v) + "]"
    return json.dumps(v)


def _days(value: Any) -> Any:
    """A whole number of days from the UI; anything else is left for the save gate to refuse."""
    if value in (None, ""):
        return DEFAULT_RETENTION_DAYS
    try:
        return int(value) if float(value) == int(float(value)) else value
    except (TypeError, ValueError):
        return value


_ONEDRIVE_LOCK = threading.Lock()
_COPIED_FROM = ".kratosforge-copied-from"  # written into the copy before its rename, removed once the setting is saved


def _copied_from(marker: Path) -> str | None:
    try:
        return marker.read_text(encoding="utf-8")
    except OSError:
        return None


def DEFAULT_PROJECT_FOLDER() -> Path:  # noqa: N802 - a constant that depends on the profile
    """Where a new metadata project goes unless the person picks a folder: in the profile, out of OneDrive."""
    return known_folders.local_folder() / "metadata"


def _project_folder(path: str) -> Path:
    """A project's folder as the app's folder picker gives it: a full path. A relative one would be
    taken from wherever the engine happened to start (#1173)."""
    folder = Path(path)
    if not folder.is_absolute():
        raise ValueError(f"Choose the project's folder by its full path, such as C:\\Users\\you\\KratosForge\\metadata, not {path!r}")
    return folder


class NoMetadataProject(NotSetUp):
    """No metadata project is open: not set up, as opposed to a project that couldn't be read."""


class MetaMixin:
    root: Path

    # ---- which project is open

    @property
    def settings_file(self) -> Path:
        return self.root / "settings.json"

    def _settings(self) -> dict[str, Any]:
        settings = read_object(self.settings_file)  # a file that isn't one object is set aside, not overwritten
        if sealed_settings.needs_sealing(settings):  # saved in the clear by an earlier version
            try:
                write_json(self.settings_file, sealed_settings.seal(settings))
            except OSError as exc:  # tried again on each read, but said once per process
                if not _seal_failed:
                    _seal_failed.append(True)
                    _log.warning("Couldn't encrypt the saved Teams addresses: %s", describe_error(exc))
        return sealed_settings.unseal(settings)

    def _save_settings(self, **changes: Any) -> None:
        settings = self._settings()
        kept = {k: v for k, v in (settings.get(sealed_settings.UNREADABLE) or {}).items() if k not in changes}
        write_json(self.settings_file, sealed_settings.seal(settings | changes | {sealed_settings.UNREADABLE: kept}))

    def _source_options(self) -> dict[str, str]:
        """OneLake access for source tables outside the environment (adopted lakehouse tables)."""
        return options_for_checked(self.auth.storage_token())  # type: ignore[attr-defined]  # meta.engine checks each address

    def _project(self) -> Project:
        path = self._settings().get("meta_project")
        if path:
            path = self._out_of_onedrive(str(path))
        if path and not Path(path).is_absolute():  # saved before full paths were required: where it points depends on the start folder
            raise NoMetadataProject(f"The metadata project was saved as {path!r}, not a full path. Open its folder again.")
        if not path or not (Path(path) / "layers.toml").exists():
            raise NoMetadataProject("No metadata project is open. Create one or open its folder.")
        # A new Project each call, never a reload of the last one: a job thread may still be reading
        # that one (the agent validates and runs it while its loop asks for the project again), and a
        # reload empties its entities before refilling them.
        project = Project(path)
        self._install_guard(project)
        remember = getattr(self, "_remember_prod_workspaces", None)
        if remember is not None:  # its Prod workspaces stay marked once it's closed (prod_writes_service.py)
            remember(project)
        return project

    def _out_of_onedrive(self, path: str) -> str:
        """The project's folder, copied out of OneDrive first when it is still where earlier versions made a new
        project (Documents\\FabricDesktop\\metadata, which OneDrive's known folder move puts in OneDrive): to
        KratosForge\\metadata in the profile, and the setting is changed to the copy. The original is left as
        it was, for the person to delete; nothing is removed. Any other folder is the person's choice and stays
        (readiness warns about one in OneDrive). Once per folder per run."""
        with _ONEDRIVE_LOCK:  # one copy at a time: a job thread may ask for the project as the app does
            return self._copy_out_of_onedrive(path)

    def _copy_out_of_onedrive(self, path: str) -> str:
        checked = self.__dict__.setdefault("_onedrive_checked", {})
        if path in checked:
            return checked[path]
        checked[path] = path
        old = known_folders.documents() / "FabricDesktop" / "metadata"
        if os.path.normcase(os.path.normpath(path)) != os.path.normcase(os.path.normpath(old)) \
                or not known_folders.in_onedrive(path) or not (Path(path) / "layers.toml").exists():
            return path
        new = DEFAULT_PROJECT_FOLDER()
        marker = new / _COPIED_FROM
        if new.exists() and _copied_from(marker) == path:
            return self._switch_to_copy(path, new, marker, checked)  # copied last run; the setting wasn't saved
        if new.exists():
            _log.warning("The metadata project in OneDrive (%s) wasn't copied out, because %s already exists.", path, new)
            return path
        work = new.with_name(new.name + ".copying")
        try:
            if work.exists():
                trees.remove(work)  # a copy an earlier run didn't finish: only ever this app's own work folder
            _log.info("Copying the metadata project out of OneDrive, from %s to %s. A large project in "
                      "Files On-Demand downloads first, so this can take a while.", path, new)
            shutil.copytree(path, work, symlinks=True)
            write_text(work / _COPIED_FROM, path)
            jsonfile.rename(work, new)  # the indexer or a scanner often holds a file just copied
        except OSError as exc:
            _log.warning("Couldn't copy the metadata project out of OneDrive (%s to %s); it stays where it is: %s",
                         path, new, describe_error(exc))
            try:
                if work.exists():
                    trees.remove(work)  # a part copy (a full disk, a junction loop) isn't left in the profile
            except OSError as left:
                _log.warning("Couldn't remove the part copy %s: %s", work, describe_error(left))
            return path
        return self._switch_to_copy(path, new, new / _COPIED_FROM, checked)

    def _switch_to_copy(self, path: str, new: Path, marker: Path, checked: dict[str, str]) -> str:
        """Point the setting at the finished copy, then drop the marker. If saving fails the marker stays,
        so the next run recognises this copy as its own and switches then."""
        self._save_settings(meta_project=str(new), meta_project_moved_from=path)
        try:
            marker.unlink()
        except OSError as exc:
            _log.warning("Couldn't remove %s: %s", marker, describe_error(exc))
        _log.info("Copied the metadata project out of OneDrive, from %s to %s. The original is left as it was.", path, new)
        checked[path] = str(new)
        return str(new)

    def _install_guard(self, project: Project) -> None:
        def guard(lakehouse_name: str, schema: str, table: str) -> str | None:
            for e in project.entities.values():
                if e.layer in project.layer_names() and project.layer(e.layer).lakehouse == lakehouse_name \
                        and e.schema == schema and e.table == table:
                    return (f"{e.name} is managed by the metadata project, so only a framework run can write it. "
                            f"Write to a scratch_ table to explore, or change {e.path.name}.")
            return None
        lakehouse.write_guard = guard

    def _job_guard(self, workspace_id: str, lakehouse_name: str, schema: str, table: str) -> str | None:
        """Why a job may not write this table: the metadata project manages it, or the workspace is
        Test's or Prod's, which change only by promote. None when no project is open or it may."""
        try:
            project = self._project()
        except LookupError:
            project = None
        if project is not None:
            for env in ("test", "prod"):
                if workspace_id in _env_workspaces(project.environments.get(env, {})):
                    return (f"This workspace is {env.title()}'s, which changes only by promote. "
                            "Point the job at a Dev or scratch workspace.")
        # WR-248: a workspace an earlier project named Prod stays Prod on this PC with no project open, as it does
        # for a notebook's changes (prod_writes_service); a job's write there would skip every typed-name check
        marked = getattr(self, "_prod_marked", None)
        if marked is not None and marked(workspace_id):
            return ("This workspace was named Prod by a project opened on this PC, and Prod changes only by promote. "
                    "Point the job at a Dev or scratch workspace.")
        if project is None:
            return None
        return lakehouse.write_guard(lakehouse_name, schema, table) if lakehouse.write_guard else None

    def _maintenance_refusal(self, operation: str, workspace_id: str, table: str) -> str | None:
        """Why OPTIMIZE, VACUUM or RESTORE from notebook code may not run on ``table``: a Test or Prod workspace
        of the open metadata project changes only by promote, and its maintenance runs from X-ray, where Vacuum and
        Optimize show what they do and are confirmed first. A capacity whose risk check is Blocked stops them too,
        as it stops X-ray's: they rewrite or delete OneLake files, which the capacity is billed for. None when they
        may run (another workspace, or a capacity whose state isn't known)."""
        try:
            project = self._project()
        except LookupError:
            project = None
        refusal = None
        for env in ("test", "prod"):
            if project is not None and workspace_id in _env_workspaces(project.environments.get(env, {})):
                refusal = (f"{_statement(operation)} on {table} from notebook code is refused: this workspace is "
                           f"{env.title()}'s, which changes only by promote. Run Optimize or Vacuum from X-ray, which "
                           "shows what it does first, or run the cell against a Dev workspace. Nothing was changed.")
                break
        if refusal is None:
            # Notebook code has no way to accept a warning, so a Warning reading refuses here too (Chris, 2026-11-18).
            refusal = self._maintenance_capacity_refusal(operation, workspace_id, table, warnings=True)
        return self._maintenance_audit(operation, workspace_id, table, refusal)

    def _maintenance_audit(self, operation: str, workspace_id: str, table: str, refusal: str | None) -> str | None:
        """The audit line for OPTIMIZE (with or without ZORDER), VACUUM or RESTORE from notebook code: the cell's own
        line holds only "(given)" for its code, so this says which table was changed and how. A run that may go ahead
        gets a ``started`` line first and is refused when it can't be written, as X-ray's Optimize and Vacuum are; a
        refusal is recorded too, but never fails because of the log."""
        log = getattr(self, "audit", None)
        if log is None:
            return refusal
        params = {"operation": operation, "workspace_id": workspace_id, "table": table}
        if refusal:
            try:
                log.record("notebook_maintenance", "error", 0.0, params, reason="refused")
            except Exception as exc:  # noqa: BLE001 - the refusal stands whatever the log does
                _log.warning("Couldn't record the refused %s on %s: %s", operation, table, describe_error(exc))
            return refusal
        try:
            log.record("notebook_maintenance", "started", 0.0, params)
        except Exception as exc:  # noqa: BLE001 - any failure to write refuses the run
            return audit.NOT_RECORDED.format(error=f"{type(exc).__name__}: {describe_error(exc)}")
        return None

    def _maintenance_capacity(self, workspace_id: str) -> dict[str, Any] | None:
        """The workspace's capacity finding from its last reading (no refresh), with ``risk_id``, a fingerprint
        of what it says, so a person who accepted a warning accepted this one. None when it isn't known: no
        workspace, or a reading that fails, which doesn't stop a run, as in every other risk check."""
        if not workspace_id:
            return None
        try:
            cap = self._risk_capacity(workspace_id, "", False, [])  # type: ignore[attr-defined]
            found = risk.check_capacity({"where": "fabric", "capacity": cap}, dt.datetime.now(dt.timezone.utc))
        except Exception as exc:  # noqa: BLE001 - unknown, as the risk check treats a failed read
            _log.info("Capacity of %s unknown: %s", workspace_id, describe_error(exc))
            return None
        if found is None:
            return None
        seen = [workspace_id, found["outcome"], found.get("title"), found.get("detail"),
                (cap or {}).get("observed_at") if isinstance(cap, dict) else None]
        return dict(found, risk_id=hashlib.sha256(json.dumps(seen, default=str).encode()).hexdigest()[:32])

    def _maintenance_capacity_refusal(self, operation: str, workspace_id: str, table: str,
                                      warnings: bool = False) -> str | None:
        """Blocked by the workspace's capacity, from its last reading, and with ``warnings`` a Warning too:
        notebook code can't accept one, so it is sent to X-ray, which shows the warning and asks."""
        found = self._maintenance_capacity(workspace_id)
        if found is not None and warnings and found["outcome"] == risk.WARNING:
            return (f"{_statement(operation)} on {table} from notebook code didn't run, because the capacity check "
                    f"has a warning ({found['title']}) and a notebook can't accept one, so nothing was changed. Run "
                    "Optimize or Vacuum from X-ray, which shows the warning and asks before it starts.")
        if found is None or found["outcome"] != risk.BLOCKED:
            return None
        return (f"{_statement(operation)} on {table} is refused: the capacity check is Blocked ({found['title']}). "
                f"{found.get('remedy') or ''} Nothing was changed.").replace("  ", " ")

    def _job_v_order_refusal(self, workspace_id: str, table: str) -> str | None:
        """Why a job's V-Order (an Optimize on the capacity, after its write) mustn't start now, as a clause, or
        None. A job runs unattended and can't accept a warning, so it starts only on a capacity known to be
        fine: Blocked, a Warning and an unknown reading all stop it, and X-ray, which shows the capacity and
        asks, is the way to V-Order the table then."""
        found = self._maintenance_capacity(workspace_id)
        if found is not None and found["outcome"] == risk.PASS:
            return None
        if found is not None and found["outcome"] == risk.BLOCKED:
            return f"the capacity check is Blocked ({found['title']})"
        if found is not None and found["outcome"] == risk.WARNING:
            return f"the capacity check has a warning ({found['title']}), and a job run can't accept one"
        # None, risk.UNKNOWN (never read, unreadable or stale) or any outcome this doesn't know: not checked.
        return "the capacity of its workspace isn't known, and a job run doesn't start an Optimize unchecked"

    def meta_project(self) -> dict[str, Any]:
        try:
            project = self._project()
        except LookupError:
            return {"path": None, "default_path": str(DEFAULT_PROJECT_FOLDER()), **describe()}
        return project.summary() | describe()

    def meta_init(self, path: str, preset: str = "3", sample: bool = True) -> dict[str, Any]:
        owner = ""
        try:
            owner = (self.auth.signed_in_user() or "").split("@")[0]  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001 - not signed in: the owner can be filled in later
            _log.info("Signed-in user unknown; the owner is left blank: %s", describe_error(exc))
        if (refusal := known_folders.onedrive_refusal(_project_folder(path), "a metadata project")):
            raise ValueError(refusal)
        init_project(_project_folder(path), preset, owner, sample)
        self._save_settings(meta_project=str(Path(path)))
        return self.meta_project()

    def meta_open(self, path: str) -> dict[str, Any]:
        if not (_project_folder(path) / "layers.toml").exists():
            raise FileNotFoundError(f"{path} isn't a metadata project (it has no layers.toml)")
        self._save_settings(meta_project=str(Path(path)))
        return self.meta_project()

    # ---- environments and stores

    def _store(self, project: Project, env: str, create: bool = False) -> Store:
        if env not in ENVIRONMENTS:
            raise ValueError(f"environment must be one of {', '.join(ENVIRONMENTS)}")
        cfg = project.environments.get(env, {})
        if cfg.get("target", "onelake" if env != "dev" else "local") == "local":
            store: Store = LocalStore(project.local_data / env, env, landing=self._landing_dir(env))
            store.landing_zones = self._landing_resolver(local=True)  # type: ignore[attr-defined]
            return store
        ws = cfg.get("workspace_id")
        if not ws:
            raise NotSetUp(f"Assign a workspace to {env.title()} first (Data mesh > Deploy > Environments and promote).")
        # environments.toml can be edited by hand: never read or write one environment's tables as another's.
        if clash := [(a, b, w) for a, b, w in _clashes(project.environments) if env in (a, b)]:
            a, b, w = clash[0]
            raise ValueError(f"{a.title()} and {b.title()} both use workspace {w}, so neither is read or written "
                             f"until one gets its own workspace (Data mesh > Deploy > Environments and promote).")
        fabric = self.fabric  # type: ignore[attr-defined]
        # Each layer's lakehouse goes in its designation's workspace, else the environment's own.
        spaces = cfg.get("workspaces") or {}
        where = {l.lakehouse: (spaces.get(l.workspace) or {}).get("id") or ws for l in project.layers}
        where[META_LAKEHOUSE] = ws
        existing: dict[str, str] = {}
        for space in dict.fromkeys(where.values()):
            found = {lh["displayName"]: lh["id"] for lh in fabric.list_lakehouses(space)}
            existing.update({name: found[name] for name, w in where.items() if w == space and name in found})
        if create:
            for name, space in where.items():
                if name not in existing:
                    existing[name] = fabric.create_lakehouse(
                        space, name, "Managed by KratosForge's metadata framework")["id"]
        # The organization's landing zone is the platform's, never created here. With the central landing
        # workspace (Preview), each source's zone is looked up on the first landing read instead.
        platform = self._platform_config().get(env, {})  # type: ignore[attr-defined]
        if platform.get("landing_id"):
            existing[LANDING_LAKEHOUSE] = platform["landing_id"]
            where[LANDING_LAKEHOUSE] = platform["workspace_id"]
        store = OneLakeStore(env, ws, existing, lambda: self.auth.storage_token(),  # type: ignore[attr-defined]
                             self.root / "onelake-cache",
                             lakehouse_workspaces={n: w for n, w in where.items() if w != ws})
        store.landing_zones = self._landing_resolver()  # type: ignore[attr-defined]
        return store

    def _landing_dir(self, env: str) -> Path:
        """This PC's landing zone for a local environment, shared by every project on the PC."""
        return self.root / "platform" / f"landing-{env}"

    def _keys_store(self, project: Project, env: str, create: bool = False) -> Store:
        """Where an environment's surrogate keys are: the platform's SQL database once they've moved
        there (keys = "platform"), else LH_Keys, on this PC for a local environment or in its Keys workspace."""
        if env not in ENVIRONMENTS:
            raise ValueError(f"environment must be one of {', '.join(ENVIRONMENTS)}")
        cfg = project.environments.get(env, {})
        if self._keys_in_platform(project, env):
            return self._platform_keys(env)  # type: ignore[attr-defined]
        if cfg.get("target", "onelake" if env != "dev" else "local") == "local":
            return LocalStore(project.local_data / f"keys-{env}", env)
        ws = cfg.get("keys_workspace_id")
        if not ws:
            raise LookupError(f"Pick a Keys workspace for {env.title()} first (Data mesh > Design > Surrogate keys).")
        fabric = self.fabric  # type: ignore[attr-defined]
        existing = {lh["displayName"]: lh["id"] for lh in fabric.list_lakehouses(ws)}
        if create and keys_mod.KEYS_LAKEHOUSE not in existing:
            existing[keys_mod.KEYS_LAKEHOUSE] = fabric.create_lakehouse(
                ws, keys_mod.KEYS_LAKEHOUSE, "Surrogate keys and source systems, managed by KratosForge")["id"]
        return OneLakeStore(env, ws, existing, lambda: self.auth.storage_token(),  # type: ignore[attr-defined]
                            self.root / "onelake-cache")

    def _keys_database(self, project: Project, env: str) -> str:
        """The SQL database an environment's keys come from once they're in the platform, else "".
        A Spark MERGE into LH_Keys would issue keys that database never sees, so there's none then."""
        if not self._keys_in_platform(project, env):
            return ""
        return "SQL_Keys" if self._keys_config().get("shared") else "SQL_Platform"  # type: ignore[attr-defined]

    def _keys_in_platform(self, project: Project, env: str) -> bool:
        """One key system for everything: once an environment's platform is in Fabric, its keys come
        from SQL_Platform, unless the project already issues keys in LH_Keys (those move first, with
        their numbers, from Surrogate keys > Move keys)."""
        cfg = project.environments.get(env, {})
        if cfg.get("keys") in ("platform", "lakehouse"):
            return cfg["keys"] == "platform"
        if not self._keys_in_fabric(env):  # type: ignore[attr-defined]
            return False
        local = cfg.get("target", "onelake" if env != "dev" else "local") == "local"
        has_lh_keys = (project.local_data / f"keys-{env}").exists() if local else bool(cfg.get("keys_workspace_id"))
        return not has_lh_keys

    def _uses_keys(self, project: Project, names: list[str] | None = None) -> bool:
        return any(keys_mod.entity_keys(e) for n, e in project.entities.items() if names is None or n in names)

    def _write_environments(self, project: Project, envs: dict[str, dict[str, Any]]) -> None:
        if errors := shared_workspaces(envs, before=project.environments):
            raise ValueError(errors[0])
        lines = ["# Each environment's workspace, and where its tables live: target = \"onelake\" (the workspace's",
                 "# lakehouses, LH_<Layer>, created when first needed) or \"local\" (offline, in .local).",
                 "# compute = \"local\" runs on this PC, \"fabric\" on the workspace's capacity.",
                 "# keys_workspace_id is the workspace that holds LH_Keys, the surrogate keys.", ""]
        lines += ["# workspaces: a workspace per designation (ingest, product, serve, sandbox); layers pick one",
                  "# with workspace = \"...\" in layers.toml. keys = \"platform\": surrogate keys are in SQL_Platform.",
                  "# require_commit: Test and Prod in OneLake only take files a pushed Git commit holds;",
                  "# false lets a promote go ahead with a note, true asks it of an environment on this PC too.", ""]
        for name in ENVIRONMENTS:
            lines.append(f"[{name}]")
            lines += [f"{k} = {_toml(v)}" for k, v in envs.get(name, {}).items()]
            lines.append("")
        write_text(project.root / "environments.toml", "\n".join(lines))

    def meta_set_environment(self, env: str, workspace_id: str | None = None, workspace_name: str | None = None,
                             target: str | None = None) -> dict[str, Any]:
        """Assign an environment's workspace, and say where its tables live.

        Every environment keeps its workspace, whichever computer runs it. ``target`` is
        "onelake" (the workspace's lakehouses, read and written from this PC or Fabric) or
        "local" (offline: Delta tables in the project's .local folder). Assigning a workspace
        without a target points the environment at it."""
        if env not in ENVIRONMENTS:
            raise ValueError(f"environment must be one of {', '.join(ENVIRONMENTS)}")
        if target not in (None, "local", "onelake"):
            raise ValueError("target is onelake (the workspace) or local (this PC only)")
        project = self._project()
        envs = {k: dict(v) for k, v in project.environments.items()}
        cfg = envs.setdefault(env, {})
        if workspace_id is not None:
            cfg["workspace_id"] = workspace_id
            cfg["workspace_name"] = workspace_name or ""
            target = target or ("onelake" if workspace_id else "local")
        if target == "onelake" and not cfg.get("workspace_id"):
            raise NotSetUp(f"Assign a workspace to {env.title()} first.")
        if target:
            cfg["target"] = target
        if cfg.get("target", "onelake" if env != "dev" else "local") == "local":
            cfg.pop("compute", None)  # Fabric can't reach tables on this PC
        self._write_environments(project, envs)
        return self.meta_project()

    def meta_create_workspace(self, env: str, name: str, capacity_id: str = "") -> dict[str, Any]:
        """Create a Fabric workspace with the user's own sign-in and assign it to the environment."""
        if env not in ENVIRONMENTS:
            raise ValueError(f"environment must be one of {', '.join(ENVIRONMENTS)}")
        name = name.strip()
        if not name:
            raise ValueError("Give the workspace a name.")
        ws = self.fabric.create_workspace(  # type: ignore[attr-defined]
            name, capacity_id, f"{env.title()} environment, managed by KratosForge's metadata framework")
        return self.meta_set_environment(env, ws["id"], ws.get("displayName") or name) | {
            "created": {"id": ws["id"], "displayName": ws.get("displayName") or name}}

    def meta_set_keys_workspace(self, env: str, workspace_id: str, workspace_name: str = "") -> dict[str, Any]:
        """Point an environment at the workspace that holds its LH_Keys."""
        project = self._project()
        if env not in ENVIRONMENTS:
            raise ValueError(f"environment must be one of {', '.join(ENVIRONMENTS)}")
        envs = dict(project.environments)
        envs[env] = dict(envs.get(env, {})) | {"keys_workspace_id": workspace_id,
                                               "keys_workspace_name": workspace_name}
        self._write_environments(project, envs)
        return self.meta_keys(env)

    # ---- entities

    def meta_entity(self, name: str, env: str = "dev") -> dict[str, Any]:
        project = self._project()
        e = project.entities[name]
        runs: list[dict[str, Any]] = []
        preview: dict[str, Any] | None = None
        try:
            store = self._store(project, env)
            log = store.meta_where("run_log", pl.col("entity") == name).reverse()
            runs = _json_rows(log.drop("steps"), 10)
            if e.layer in project.layer_names():
                preview = _preview(store, project.layer(e.layer).lakehouse, e.schema, e.table, 50)
        except Exception as exc:  # noqa: BLE001 - the config is still useful when the environment can't be read
            runs = [{"status": "unavailable", "message": str(exc)}]
        errors = [x for x in project.summary()["errors"] if x.startswith(name + ":")]
        keys_sql, keys_from = None, self._keys_database(project, env)
        if keys_mod.entity_keys(e) and not errors and "entity" in e.spec.get("source", {}) and not keys_from:
            keys_sql = keys_mod.merge_sql(project, e, project.environments.get(env, {}).get("keys_workspace_name", ""))
        return e.summary() | {"text": e.path.read_text(encoding="utf-8"), "impact": impact(project, name),
                              "runs": runs, "preview": preview, "errors": errors, "keys_sql": keys_sql,
                              "keys_from": keys_from}

    def meta_save_entity(self, name: str, text: str, confirm_name: str | None = None,
                         keep_line_endings: bool = False) -> dict[str, Any]:
        """Save an entity file. TOML that doesn't parse is refused; other problems are listed. A Delta
        table features setting that is wrong, or that breaks one of the table's readers without
        ``confirm_name`` (the table's full name, typed), is refused too (delta_profile.confirm_choice).
        ``keep_line_endings`` writes ``text`` with the line endings it already has, not this OS's (WR-455 keeps
        the entity file's own, so Git shows only the changed line)."""
        project = self._project()
        try:
            spec = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise ValueError(f"Not saved: the file isn't valid TOML ({exc})") from exc
        except (ValueError, RecursionError):  # tomllib's own limits: a 5,000-digit number, deep nesting
            raise ValueError("Not saved, because the file holds a number too long or lists or tables nested too "
                             "deep to read. Fix that line, then save again.") from None
        new_name = spec.get("name")
        if not new_name:
            raise ValueError("Not saved: the file needs a name, like name = \"silver.orders\"")
        if shape := spec_shape_problem(spec):
            raise ValueError(f"Not saved, because {shape}. Fix that line, then save again.")
        for n in (name, new_name):
            if problem := entity_name_problem(n):
                raise ValueError(f"Not saved: {n}: {problem}")
        old = project.entities[name].spec if name in project.entities else {}
        accepted = delta_profile.confirm_choice(new_name, old, spec, confirm_name)
        if accepted is not None:
            text = with_delta_choice(text, spec.get("delta_features"), spec.get("delta_readers"), accepted)
        path = project.entities_dir / f"{new_name}.toml"
        if new_name != name:
            if path.exists():
                raise ValueError(f"Not saved: {new_name} already exists")
            downstream = impact(project, name) if name in project.entities else []
            if downstream:
                raise GateError("save", [f"can't rename {name}: {', '.join(downstream)} read it"])
        old_path = project.entities_dir / f"{name}.toml"
        before = {p: p.read_bytes() if p.exists() else None for p in (path, old_path)}
        write_text(path, text, newline="" if keep_line_endings else None)
        if new_name != name:  # only once the new file is in place, so a failed save loses neither
            old_path.unlink(missing_ok=True)
        try:
            return self.meta_entity(new_name)
        except Exception as exc:
            # A file this app can't open again is never left behind: put back what was there.
            for p, was in before.items():
                if was is None:
                    p.unlink(missing_ok=True)
                else:
                    write_bytes(p, was)
            raise ValueError(f"Not saved: {new_name} couldn't be opened with this change "
                             f"({describe_error(exc)}). Nothing was changed. Fix what the error names, "
                             "then save again.") from exc

    def meta_set_delta_features(self, name: str, delta_features: str | None = None,
                                delta_readers: list[str] | None = None, confirm_name: str | None = None) -> dict[str, Any]:
        """Set which Delta table features a publish may leave on this entity's table (Preview): None or ""
        for the default (the modern profile), or one of delta_profile.TABLE_CHOICES. ``delta_readers``
        replaces the table's readers (None keeps them). A choice that breaks one of the readers is refused
        unless ``confirm_name`` is the table's full name, as the person typed it."""
        project = self._project()
        if name not in project.entities:
            raise ValueError(f"{name} isn't an entity in this project, so nothing was changed. Open the project "
                             "that has it, then choose again.")
        e = project.entities[name]
        spec = dict(e.spec)
        spec["delta_features"] = delta_features or None
        if delta_readers is not None:
            readers = list(dict.fromkeys(delta_readers))
            spec["delta_readers"] = None if tuple(readers) == delta_profile.DEFAULT_READERS else readers
        spec = {k: v for k, v in spec.items() if v is not None}
        accepted = delta_profile.confirm_choice(name, e.spec, spec, confirm_name)
        if accepted is not None:
            text = e.path.read_text(encoding="utf-8")
            write_text(e.path, with_delta_choice(text, spec.get("delta_features"), spec.get("delta_readers"), accepted))
        return self.meta_project()

    def meta_new_entity(self, template: str, name: str, source: str = "", keys: list[str] | None = None,
                        owner: str = "") -> dict[str, Any]:
        project = self._project()
        if template not in TEMPLATES:
            raise ValueError(f"template must be one of {', '.join(TEMPLATES)}")
        if name in project.entities:
            raise ValueError(f"{name} already exists")
        if problem := entity_name_problem(name):
            raise ValueError(f"{name}: {problem}")
        layer = name.split(".")[0]
        if layer not in project.layer_names():
            raise ValueError(f"{layer} is not a layer; use one of {', '.join(project.layer_names())}")
        sample = None
        if template in ("files", "landing") and source:
            try:
                store = self._store(project, "dev")
                # Dev reads no zone it doesn't read in a run: the contract then starts with a placeholder.
                where = (Engine(project, store).landing_lakehouse(source) if template == "landing"
                         else project.layer(layer).lakehouse)
                sample, _ = store.read_files(where, source)
            except Exception:  # noqa: BLE001 - no files yet: the contract starts with a placeholder column
                sample = None
        if not owner:
            try:
                owner = (self.auth.signed_in_user() or "").split("@")[0]  # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001 - no signed-in user leaves the owner blank
                owner = ""
        text, files = entity_text(project, template, name, owner, source, keys, sample)
        for rel, content in files.items():
            p = project.root / rel
            if not p.exists():
                p.parent.mkdir(parents=True, exist_ok=True)
                write_text(p, content)
        write_text(project.entities_dir / f"{name}.toml", text)
        return self.meta_entity(name)

    def meta_delete_entity(self, name: str) -> dict[str, Any]:
        project = self._project()
        downstream = impact(project, name)
        if downstream:
            raise GateError("save", [f"can't delete {name}: {', '.join(downstream)} read it"])
        jsonfile.unlink(project.entities[name].path, missing_ok=False)
        return {"deleted": name}

    def meta_set_layers(self, layers: list[dict[str, Any]]) -> dict[str, Any]:
        project = self._project()
        project.set_layers([Layer(name=l["name"].strip().lower(), drift=l.get("drift", "ignore_new"),
                                  required_checks=list(l.get("required_checks", [])),
                                  reads_from=list(l.get("reads_from", [])), description=l.get("description", ""),
                                  require_keys=bool(l.get("require_keys", False)),
                                  retention_days=_days(l.get("retention_days")),
                                  workspace=str(l.get("workspace") or ""))
                            for l in layers])
        return self.meta_project()

    # ---- runs

    def meta_run(self, names: list[str] | None = None, env: str = "dev", backfill: str | None = None,
                 cascade: bool = False) -> list[dict[str, Any]]:
        project = self._project()
        if self._compute(project, env) == "fabric":  # type: ignore[attr-defined]
            store = self._store(project, env, create=env == "dev")
            return self._run_in_fabric(project, env, store, names, backfill, cascade)  # type: ignore[attr-defined]
        return self._run_here(project, env, names, backfill, cascade)

    def meta_preflight(self, name: str, env: str = "dev", backfill: str | None = None) -> dict[str, Any]:
        """What running ``name`` on this PC would read and whether it fits in memory, from the Delta
        log only: for the run dialog."""
        project = self._project()
        store = self._store(project, env)
        project = self._released(project, env, store)
        engine = Engine(project, store, source_options=self._source_options,
                        link_table=self._link_table(project, env))  # type: ignore[attr-defined]
        return engine.preflight(name, backfill)

    def _released(self, project: Project, env: str, store: Store) -> Project:
        """What ``env`` runs: in Test and Prod, the files of the release it is on, as it keeps them
        (meta/snapshot.py), whatever this folder holds now. An environment last promoted before
        releases kept their files runs this folder, which must then be on that release."""
        if env == "dev":
            return project
        deps = store.meta_where("deployments", pl.col("env") == env)
        if not deps.height or deps["version"][-1] == project.version:
            return project
        try:
            return snapshot.restore(project, store, deps["version"][-1])
        except LookupError:
            return project  # Engine.check_deployed says the folder isn't on the release

    def lease_backend(self, project: Project, env: str, store: Store, ttl: float = 120) -> Backend:
        """Where an environment's per-table leases live: its LH_Meta, or a local folder (leases.py)."""
        if isinstance(store, OneLakeStore):
            meta_id = store.lakehouse_ids.get(META_LAKEHOUSE)
            if not meta_id:
                raise NotSetUp(f"{META_LAKEHOUSE} doesn't exist in the {env} workspace yet; promote to {env} first")
            return OneLakeBackend(store.workspace_id, meta_id, self.auth.storage_token,  # type: ignore[attr-defined]
                                  timeout=lease_timeout(ttl))
        if isinstance(store, LocalStore):
            return LocalBackend(store.root / "_leases")
        raise TypeError(f"no lease backend for {type(store).__name__}")

    def _table_lock(self, project: Project, env: str, store: Store, owner: str = WRITER, seconds: float = 120,
                    guard: Callable[[], None] | None = None) -> Callable[[Any], AbstractContextManager[None]]:
        """The Engine's ``table_lock``: each table is written under the environment's lease on it and,
        in OneLake, the lease in the table's own lakehouse that notebooks and jobs hold too.
        ``guard`` runs once both are held, before anything is written."""
        leases = Leases(self.lease_backend(project, env, store, ttl=seconds), owner=owner, ttl=seconds, wait=seconds)

        @contextmanager
        def table_lock(e: Any) -> Iterator[None]:
            lakehouse = project.layer(e.layer).lakehouse
            with ExitStack() as held:
                held.enter_context(leases.hold(table_key(lakehouse, e.schema, e.table)))
                if isinstance(store, OneLakeStore) and (lakehouse_id := store.lakehouse_ids.get(lakehouse)):
                    held.enter_context(onelake_table_lease(
                        store.workspace_of(lakehouse), lakehouse_id, e.schema, e.table,
                        self.auth.storage_token, owner=owner, ttl=seconds, wait=seconds))  # type: ignore[attr-defined]
                if guard:
                    guard()
                yield
        return table_lock

    def _run_here(self, project: Project, env: str, names: list[str] | None = None, backfill: str | None = None,
                  cascade: bool = False) -> list[dict[str, Any]]:
        """Run on this PC, whatever the environment's compute (schedules on this PC use it)."""
        store = self._store(project, env, create=env == "dev")
        project = self._released(project, env, store)
        keys_store = self._keys_store(project, env, create=env == "dev") if self._uses_keys(project, names) else None
        engine = Engine(project, store, keys_store=keys_store, source_options=self._source_options,
                        link_table=self._link_table(project, env),  # type: ignore[attr-defined]
                        table_lock=self._table_lock(project, env, store))
        if cascade and names and len(names) == 1:
            results: list[RunResult] = engine.backfill(names[0])
        else:
            results = engine.run_many(names, backfill=backfill)
        out = [r.to_dict() for r in results]
        self._after_run(project, env, store, out)  # type: ignore[attr-defined]
        # Off until the environment sets openlineage_url; recorded in this app's audit trail (WR-450).
        lineage_push.send(project, env, store, out, audit=getattr(self, "lineage_audit", None) or getattr(self, "audit", None))
        return out

    def meta_runs(self, env: str = "dev", limit: int = 100) -> list[dict[str, Any]]:
        project = self._project()
        log = self._store(project, env).meta("run_log").reverse()
        return [r | {"ran_on": ran_on(r)} for r in _json_rows(log, limit)]

    def meta_runs_by_entity(self, env: str = "dev", per_entity: int = 20, recent: int = 0) -> list[dict[str, Any]]:
        """Each entity's runs an evaluation needs (workloads/evaluate.py), newest first: its newest
        ``per_entity`` runs that ended with a verdict, its newest run, and its newest ok and
        needs_decision runs wherever they are. Other entities' runs, however many, crowd none out.
        ``recent`` also keeps each entity's newest ``recent`` runs of any status (skipped too), for
        views that list a table's run history."""
        project = self._project()
        log = self._store(project, env).meta("run_log").reverse()
        status = pl.col("status")
        verdict = status.is_in(["ok", "failed", "needs_decision"]).fill_null(False)

        def first(when: pl.Expr) -> pl.Expr:
            when = when.fill_null(False)
            return when & (when.cast(pl.Int64).cum_sum().over("entity") == 1)

        keep = ((verdict & (verdict.cast(pl.Int64).cum_sum().over("entity") <= per_entity))
                | (pl.int_range(pl.len()).over("entity") < max(recent, 1))
                | first(status == "ok") | first(status == "needs_decision"))
        return [r | {"ran_on": ran_on(r)} for r in _json_rows(log.filter(keep), log.height)]

    def meta_promised_since(self, env: str) -> dict[str, str]:
        """When each entity's freshness promise reached ``env``: the oldest release (meta.entities,
        written by every promote) of the newest unbroken run of releases whose entity file promised
        freshness there. An entity no release promised there (Dev, which is never promoted to) has none."""
        project = self._project()
        out: dict[str, str] = {}
        for r in self._store(project, env).meta("entities").iter_rows(named=True):  # oldest first
            name = r.get("name") or ""
            try:
                p = freshness_mod.promise(tomllib.loads(r.get("config") or ""))
            except (tomllib.TOMLDecodeError, AttributeError, TypeError):  # not a table of tables
                p = None
            if p and env in p["envs"] and r.get("at"):
                out.setdefault(name, str(r["at"]))
            else:
                out.pop(name, None)
        return out

    def meta_run_detail(self, run_id: str, env: str = "dev") -> dict[str, Any]:
        project = self._project()
        store = self._store(project, env)
        run = store.meta_where("run_log", pl.col("run_id") == run_id)
        if not run.height:
            raise KeyError(f"no run {run_id} in {env}")
        row = _json_rows(run, 1)[0]
        row["ran_on"] = ran_on(row)
        row["steps"] = json.loads(row.get("steps") or "[]")
        row["dq"] = _json_rows(store.meta_where("dq_results", pl.col("run_id") == run_id), 100)
        return row

    def meta_preview(self, name: str, env: str = "dev", limit: int = 100) -> dict[str, Any]:
        project = self._project()
        e = project.entities[name]
        out = _preview(self._store(project, env), project.layer(e.layer).lakehouse, e.schema, e.table, limit)
        return out or {"columns": [], "rows": [], "total": 0}

    # ---- promote

    def _confirm_name(self, project: Any, env: str) -> str:
        """The name a promote, rollback or restore in ``env`` waits for, or "" when it asks for none: Prod's
        workspace name (WR-250), or the workspace's own when a project opened on this PC named it Prod, as
        another project's Test can be (WR-251)."""
        if env == "prod":
            return prod_name(project)
        cfg = project.environments.get(env, {}) or {}
        if any(self._prod_marked(ws) for ws in sorted(_env_workspaces(cfg))):  # type: ignore[attr-defined]
            return str(cfg.get("workspace_name") or cfg.get("workspace_id"))
        return ""

    def _confirm_typed(self, project: Any, env: str, confirm_name: str, doing: str, nothing: str) -> None:
        """Refuse unless ``confirm_name`` is exactly the name ``_confirm_name`` asks for. It is a guard parameter,
        so the audit line is written before the change runs (audit.fails_closed)."""
        if env == "prod":
            prod_typed(project, env, confirm_name, doing, nothing)
            return
        name = self._confirm_name(project, env)
        if name and confirm_name != name:
            raise PermissionError(f"{name} is another project's Prod workspace on this PC, so {doing} runs only after "
                                  f"you type its name to confirm. {nothing}")

    def meta_promote_check(self, source: str, target: str) -> dict[str, Any]:
        project = self._project()
        try:
            errors = promote_checks(project, self._store(project, source), target, dt.date.today())
        except LookupError as exc:
            errors = [str(exc)]
        test_errors, tests = self._test_gate(project)  # type: ignore[attr-defined]
        errors += test_errors
        cfg = project.environments.get(target, {})
        if (project.key_tables or project.source_systems) and cfg.get("target", "onelake") != "local" \
                and not cfg.get("keys_workspace_id") and not self._keys_in_platform(project, target):
            errors.append(f"Pick a Keys workspace for {target.title()} first (Data mesh > Design > Surrogate keys)")
        errors += self._product_gate(project)
        breaking, notes = self._breaking_gate(project, target)
        errors += breaking
        deprecated, link_notes = self._deprecation_gate(project)
        errors += deprecated
        notes += link_notes + self._window_gate(project, target)
        git = release.status(project.root)
        unreleased, more = self._release_gate(project, target, git)
        errors += unreleased
        duty_errors, duty_notes = self._duties_gate(project, source, target)
        errors += duty_errors
        policies = self.governance_promote_gate(target)  # type: ignore[attr-defined]
        errors += policies["errors"]
        return {"source": source, "target": target, "version": project.version, "errors": errors, "tests": tests,
                "notes": notes + more + duty_notes + policies["notes"], "git": git,
                "policy_exceptions": policies["excepted"],
                **({"confirm_name": name} if (name := self._confirm_name(project, target)) else {})}

    def meta_promote(self, source: str, target: str, confirm_name: str = "") -> dict[str, Any]:
        project = self._project()
        src = self._store(project, source)
        errors = promote_checks(project, src, target, dt.date.today())
        errors += self._test_gate(project)[0]  # type: ignore[attr-defined]  # custom code is tested before it moves on
        errors += self._product_gate(project)
        breaking, notes = self._breaking_gate(project, target)
        errors += breaking
        deprecated, link_notes = self._deprecation_gate(project)
        errors += deprecated
        notes += link_notes
        window = self._window_gate(project, target)
        git = release.status(project.root)
        unreleased, release_notes = self._release_gate(project, target, git)
        errors += unreleased
        errors += self._duties_gate(project, source, target, src)[0]
        policies = self.governance_promote_gate(target)  # type: ignore[attr-defined]  # Block policies (GOV-003)
        errors += policies["errors"]
        if errors:
            raise GateError("promote", errors)
        self._confirm_typed(project, target, confirm_name, "promoting to it", "Nothing was promoted.")
        target_store = self._store(project, target, create=True)
        uses_keys = bool(project.key_tables or project.source_systems)
        keys_store = self._keys_store(project, target, create=True) if uses_keys else None  # fails before promoting
        self._set_up_sign_in()  # so the record names the account, in a new session too
        result = promote(project, src, target_store, dt.date.today(),
                         release=release.record(project, source, target, git, self._signed_in_object_id()))
        if keys_store is not None:
            # Each environment issues its own keys; promote copies the source systems and seeds new key tables.
            result["keys"] = keys_mod.sync(project, keys_store)
        if project.source_systems and project.environments.get(target, {}).get("workspace_id"):
            try:  # so notebooks in the target read its own connections from VL_Sources
                self._publish_varlib(project, target)  # type: ignore[attr-defined]
                result["variable_library"] = "updated"
            except Exception as exc:  # noqa: BLE001 - the promote itself worked; publish it from Source systems
                result["variable_library"] = f"not updated: {exc}"
        if notes:
            result["breaking"] = notes
        if window:
            result["change_window"] = window
        if release_notes:
            result["release"]["notes"] = release_notes
        if policies["excepted"] or policies["notes"]:
            result["policies"] = {"excepted": policies["excepted"], "notes": policies["notes"]}
        if project.products:
            try:  # so other teams' links find this environment's tables
                published = self.mesh_publish(target)  # type: ignore[attr-defined]
                result["products"] = published["published"]
                if published.get("problems"):
                    result["product_problems"] = published["problems"]
            except Exception as exc:  # noqa: BLE001 - the promote itself worked; publish again from Data mesh > Products and links > Data products
                result["products"] = f"not published: {exc}"
        if self._compute(project, target) == "fabric":  # type: ignore[attr-defined]
            try:  # so scheduled runs in Fabric pick up the promoted version
                self._fabric_bundle(project, target, target_store)  # type: ignore[attr-defined]
                result["fabric"] = "synced"
            except Exception as exc:  # noqa: BLE001 - the promote itself worked; the next run uploads again
                result["fabric"] = f"not synced: {exc}"
        return result

    def meta_impact(self, name: str, column: str, change: str = "drop", new_name: str | None = None,
                    new_type: str | None = None) -> dict[str, Any]:
        """What dropping, renaming or retyping ``name.column`` would break or should be checked, from the
        project's files. Nothing runs and nothing changes."""
        return change_impact.column_impact(self._project(), name, column, change, new_name, new_type)

    def meta_rename_preview(self, name: str, column: str, new_name: str) -> dict[str, Any]:
        """Rename and fix them (WR-1167): the lines renaming ``name.column`` would change in each entity file
        that can be fixed, and what's left for the person. Writes nothing."""
        return rename_fix.preview(self._project(), name, column, new_name)

    def meta_rename_apply(self, name: str, column: str, new_name: str, fingerprints: dict[str, str]) -> dict[str, Any]:
        """Write the files a rename preview showed, for the entities picked, only if none changed since the
        preview; then the save gate's problems, as a save lists them. Python is never written."""
        project = self._project()
        out = rename_fix.apply(project, name, column, new_name, fingerprints)
        return {**out, "errors": validate(self._project())}

    def meta_edit_impact(self, name: str, text: str) -> dict[str, Any]:
        """Before a save: what the contract changes in ``text`` would break. TOML that doesn't parse has
        nothing to compare; the save itself says why."""
        try:
            spec = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            return {"entity": name, "changes": []}
        return {"entity": name, "changes": change_impact.edit_impact(self._project(), name, spec)}

    def _openlineage(self, env: str) -> tuple[Project, dict[str, Any]]:
        project = self._project()
        store = self._store(project, env)
        runs = json.loads(store.meta("run_log").select("run_id", "entity", "status", "started_at", "seconds").write_json())
        workspace = store.workspace_id if isinstance(store, OneLakeStore) else None
        return project, openlineage.run_events(project, runs, env, workspace)

    def meta_openlineage_preview(self, env: str = "dev") -> dict[str, Any]:
        """How many OpenLineage events an export would write for ``env``, and which entities it leaves out
        and why. Writes nothing."""
        _, out = self._openlineage(env)
        return {"env": env, "namespace": out["namespace"], "events": len(out["events"]), "left_out": out["left_out"]}

    def meta_openlineage_export(self, env: str = "dev") -> dict[str, Any]:
        """OpenLineage run events for each entity's last run in ``env``, one JSON event per line (the
        format OpenLineage's file transport writes), as a new file in Downloads; never replaces a file."""
        from . import sql_exec

        project, out = self._openlineage(env)
        if not out["events"]:
            raise ValueError(f"Nothing to export: no entity has a finished run in {env.title()} yet")
        folder = known_folders.export_folder()
        folder.mkdir(parents=True, exist_ok=True)
        base = re.sub(r"[^\w.-]+", "_", f"{project.root.name}-{env}-openlineage")
        path = sql_exec._reserve(folder, base, ".jsonl")  # reserved empty, so no other file is overwritten
        write_text(path, "".join(json.dumps(e, separators=(",", ":")) + "\n" for e in out["events"]), newline="\n")
        return {"path": str(path), "events": len(out["events"]), "left_out": out["left_out"]}

    def meta_allow_lineage_host(self, host: str) -> dict[str, Any]:
        """Let runs on this PC send lineage to ``host`` from now on (WR-695), after the person confirmed it on
        a run's "Lineage not sent" result. Kept in this PC's settings, not the project's files."""
        return {"host": str(host).strip().rstrip(".").lower(), "hosts": lineage_push.allow_host(host)}

    def meta_lineage(self, name: str, column: str | None = None) -> dict[str, Any]:
        """Column lineage from the project's files: every column of ``name``, or, for one column,
        the steps back to where it starts and every column built from it further on."""
        project = self._project()
        if name not in project.entities:
            raise LookupError(f"No entity {name}")
        if column is None:
            return {"entity": name, "columns": lineage.entity_columns(project, name)}
        return {"entity": name, "column": column, "upstream": lineage.upstream(project, name, column),
                "downstream": lineage.downstream(project, name, column)}

    def meta_git_status(self) -> dict[str, Any]:
        """Where the project's files stand in Git (read with this PC's git; no network)."""
        return release.status(self._project().root)

    def meta_releases(self, env: str) -> dict[str, Any]:
        """Every release to ``env``, newest first, and whether each can be rolled back to. Reads only."""
        project = self._project()
        try:
            history = releases(self._store(project, env))
        except Exception as exc:  # noqa: BLE001 - the environment can't be read: say so
            return {"env": env, "releases": [], "problem": str(exc)}
        return {"env": env, "releases": history, "problem": None,
                **({"confirm_name": name} if (name := self._confirm_name(project, env)) else {})}

    def meta_rollback_preview(self, env: str, version: str) -> dict[str, Any]:
        """What rolling ``env`` back to ``version`` changes, by meaning, entity by entity. Reads only."""
        project = self._project()
        store = self._store(project, env)
        history = releases(store)
        if not history:
            raise LookupError(f"Nothing has been promoted to {env.title()} yet.")
        configs = store.meta("entities")

        def texts(v: str) -> dict[str, str]:
            rows = configs.filter(pl.col("version") == v).unique("name", keep="last")
            return {r["name"]: r["config"] for r in rows.iter_rows(named=True)}
        changes = diff_mod.project_changes(texts(history[0]["version"]), texts(version))
        return {"env": env, "from": history[0]["version"], "to": version, "entities": changes}

    def meta_rollback(self, env: str, version: str, confirm_name: str = "") -> dict[str, Any]:
        """Put Test or Prod back on an earlier release, from the files that environment keeps. The
        workspace role check of a promote applies; tables keep their rows until their next run."""
        if env == "dev":
            raise ValueError("Dev runs this folder; roll back with Git instead.")
        project = self._project()
        errors, _ = self._duties_gate(project, env, env, separation=False)  # undoing a release isn't a second promote
        if errors:
            raise GateError("rollback", errors)
        self._confirm_typed(project, env, confirm_name, "rolling it back", "Nothing was rolled back.")
        store = self._store(project, env)
        self._set_up_sign_in()  # so the record names the account, in a new session too
        result = rollback(project, store, version, duties.current_user(), self._signed_in_object_id())
        released = result.pop("project")
        if self._compute(project, env) == "fabric":  # type: ignore[attr-defined]
            try:  # so scheduled runs in Fabric run the release rolled back to
                self._fabric_bundle(released, env, store)  # type: ignore[attr-defined]
                result["fabric"] = "synced"
            except Exception as exc:  # noqa: BLE001 - the rollback itself worked; the next run uploads again
                result["fabric"] = f"not synced: {exc}"
        return result

    def meta_last_release(self, env: str) -> dict[str, Any]:
        """The last release promoted to ``env`` from its ``meta.deployments`` row, and whether the
        stored receipt still hashes to its id. Reads only."""
        project = self._project()
        try:
            deps = self._store(project, env).meta("deployments")
        except Exception as exc:  # noqa: BLE001 - the environment can't be read: say so
            return {"env": env, "release": None, "problem": str(exc)}
        rows = [r for r in deps.iter_rows(named=True) if r.get("env") == env] if deps.height else []
        if not rows:
            return {"env": env, "release": None, "problem": None}
        row = rows[-1]
        keep = ("version", "source_env", "at", "commit", "branch", "dirty", "pushed", "engine_version", "lock_hash",
                "by", "receipt_id")
        out = {k: row.get(k) for k in keep}
        receipt = row.get("receipt")
        out["verified"] = release.verified(receipt, row.get("receipt_id"))
        out["receipt"] = receipt  # the canonical record, for Copy record
        return {"env": env, "release": out, "problem": None}

    def _release_gate(self, project: Project, target: str, git: dict[str, Any]) -> tuple[list[str], list[str]]:
        """Promoting files no pushed commit holds. Chris decided (D1, 2026-10-25) that Test and Prod
        only take released files, so this blocks when the target's tables are in OneLake. An environment
        kept on this PC is a note, as is any environment with ``require_commit = false`` in
        environments.toml; ``require_commit = true`` blocks on this PC too."""
        found = release.problems(git)
        if not found or target == "dev":
            return [], []
        cfg = project.environments.get(target, {})
        if cfg.get("require_commit", cfg.get("target", "onelake") != "local"):
            errors = [f"{target.title()} only takes released files: {p}" for p in found]
            if "require_commit" not in cfg:  # the default, not the team's own choice: say how to go ahead without Git
                errors[-1] = errors[-1].rstrip(".") + (f". To promote without a pushed commit, set require_commit = false under [{target}] "
                               "in environments.toml")
            return errors, []
        return [], [f"The release record can't name a pushed commit that holds these files: {'; '.join(found)}"]

    def _set_up_sign_in(self) -> None:
        """In a new session nothing may have called Fabric yet, so the sign-in isn't set up and no one
        reads as signed in. Set it up from its cache: never a window, and never a sign-in."""
        if getattr(self, "_auth", None) is not None:
            return
        try:
            self.auth  # type: ignore[attr-defined]  # noqa: B018
        except Exception as exc:  # noqa: BLE001 - then no one reads as signed in
            _log.info("Couldn't set up the sign-in to read who is signed in: %s", describe_error(exc))

    def _signed_in_object_id(self) -> str | None:
        """The signed-in person's Entra object id, for release records; None when not signed in.
        Never starts a sign-in."""
        auth = getattr(self, "_auth", None)
        try:
            return getattr(auth, "signed_in_object_id", lambda: None)()
        except Exception as exc:  # noqa: BLE001 - the record then names the PC login only
            _log.info("No signed-in object id for the release record: %s", describe_error(exc))
            return None

    def _duties_gate(self, project: Project, source: str, target: str,
                     src: Any = None, separation: bool = True) -> tuple[list[str], list[str]]:
        """Before writing to Test or Prod: the person's workspace roles there, and with
        ``separate_promoter = true`` on the target, that they didn't promote this version to the
        source themselves (FD-130). Reads only; see duties.py."""
        cfg = project.environments.get(target, {})
        if target == "dev":
            return [], []
        errors: list[str] = []
        notes: list[str] = []
        if cfg.get("separate_promoter") and separation:
            try:
                store = src or self._store(project, source)
                deps = store.meta("deployments")
                rows = [r for r in deps.iter_rows(named=True)
                        if r.get("env") == source and r.get("version") == project.version] if deps.height else []
            except Exception:  # noqa: BLE001 - promote_checks already says when the source can't be read
                rows = []
            last = rows[-1] if rows else {}
            their_id = duties.recorded_object_id(last.get("receipt"))
            if their_id:
                self._set_up_sign_in()
            my_id = self._signed_in_object_id()
            if their_id and not my_id:
                # The record names who promoted to the source by account; comparing PC login names
                # instead would let the same person through from another PC.
                errors.append(f"{target.title()} needs someone other than whoever promoted metadata "
                              f"{project.version} to {source.title()}, and KratosForge couldn't tell who is "
                              "signed in to check. Sign in again.")
            else:
                problem = duties.separation_problem(source, target, project.version, last.get("by"),
                                                    duties.current_user(), their_id, my_id)
                if problem:
                    errors.append(problem)
                if last and (note := duties.separation_note(their_id, my_id)):
                    notes.append(note)
        if cfg.get("target", "onelake") == "local":
            return errors, notes  # tables on this PC: no workspace roles to check
        spaces = {cfg.get("workspace_id"): cfg.get("workspace_name")} | {
            (s or {}).get("id"): (s or {}).get("name") for s in (cfg.get("workspaces") or {}).values()}
        for ws, name in spaces.items():
            if not ws:
                continue
            label = f"{target.title()} workspace {name or ws}"
            try:
                assignments, error = self.fabric.list_role_assignments(ws), None  # type: ignore[attr-defined]
            except Exception as exc:  # noqa: BLE001 - reading roles can need more than writing tables
                assignments, error = None, str(exc)
            # Who you are is read only now: in a new session the sign-in exists once Fabric has been
            # called, and reading it before then found no one, so you were never on the list.
            auth = getattr(self, "_auth", None)  # never start a sign-in here
            try:
                me = {v.lower() for v in (getattr(auth, "signed_in_object_id", lambda: None)(),
                                          getattr(auth, "signed_in_user", lambda: None)()) if v}
            except Exception as exc:  # noqa: BLE001 - no one read: blocks below
                _log.info("Couldn't read who is signed in for the role check: %s", describe_error(exc))
                me = set()
            if not me:  # with no one to look for, the check can't pass anyone
                errors.append(f"Couldn't tell who is signed in, so KratosForge can't check your role in {label}. "
                              "Sign in again.")
                continue
            e, n = duties.role_problems(label, assignments, me, error)
            errors += e
            notes += n
        return errors, notes

    def _breaking_gate(self, project: Project, target: str) -> tuple[list[str], list[str]]:
        """Columns other projects read in ``target`` may not be dropped or retyped without a new
        product version (mesh.breaking_changes). Unreachable catalog: a note, not a block."""
        if not any(p.status != "draft" for p in project.products.values()):
            return [], []
        try:
            published = self._catalog().call("list_products")  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001 - the promote itself doesn't need the catalog
            return [], [f"couldn't check what other projects read ({exc}); check the products' consumers before promoting"]
        return mesh.breaking_changes(project, published, target, mesh.utc_today())

    def _deprecation_gate(self, project: Project) -> tuple[list[str], list[str]]:
        """A link to a product deprecated on a date that has come blocks the promote; one with a date
        ahead is a note (mesh.deprecated_links). Runs aren't stopped. Unreachable catalog: a note."""
        if not project.links:
            return [], []
        try:
            published = self._catalog().call("list_products")  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001 - the promote itself doesn't need the catalog
            return [], [f"couldn't check whether the products this project links to are deprecated ({exc})"]
        return mesh.deprecated_links(project, published, mesh.utc_today())

    def _window_gate(self, project: Project, target: str) -> list[str]:
        """A warning when this promote changes products other projects read in ``target`` outside the
        platform's change window (mesh.change_window_notes). Never a block. A platform without a window,
        or one made before change windows, says nothing; an unreachable one is a note."""
        if not any(p.status != "draft" for p in project.products.values()):
            return []
        try:
            window = self._catalog().call("change_window")  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001 - the promote itself doesn't need the platform
            if isinstance(exc, (LookupError, ValueError)):
                return []  # an older UDF_Platform: no change window to keep
            return [f"couldn't check the platform's change window ({exc})"]
        if not (isinstance(window, dict) and window.get("window")):
            return []
        try:
            published = self._catalog().call("list_products")  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001 - a failed check is reported as a problem, not a crash
            return [f"couldn't check who reads what's changing for the change window ({exc})"]
        return mesh.change_window_notes(window["window"], project, published, target,
                                        dt.datetime.now(dt.timezone.utc))

    def _product_gate(self, project: Project) -> list[str]:
        """Products other teams read must be documented and owned before they move on."""
        if not project.products:
            return []
        try:
            saved = self._catalog().call("enrichment", project=mesh.project_name(project))  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001 - the catalog is unreachable: judge on the text in Git alone
            # Text checks still run on the files, but a product that shares data can't be checked
            # against its data's classification without the catalog, so it doesn't move on.
            shared = [p.name for p in project.products.values()
                      if p.status == "published" and p.access != "private" and p.ports]
            return mesh.publish_problems(project, {}) + [
                f"products/{n}: couldn't read the catalog's classifications, so the product can't be checked. "
                "Check the catalog is reachable, then try again" for n in shared]
        return mesh.publish_problems(project, saved)

    # ---- surrogate keys and source systems

    def meta_keys(self, env: str = "dev", platform: bool = False) -> dict[str, Any]:
        """The project's key tables and source systems. With ``platform``, also the platform's one
        list of source systems and how the project's own compare with it (Sources this project reads)."""
        project = self._project()
        summary = project.summary()
        cfg = project.environments.get(env, {})
        local = cfg.get("target", "onelake" if env != "dev" else "local") == "local"
        tables, problem = summary["key_tables"], None
        try:
            store = self._keys_store(project, env)
            tables = [t | keys_mod.key_stats(store, project.key_tables[t["name"]]) for t in tables]
        except Exception as exc:  # noqa: BLE001 - the definitions are still useful when LH_Keys can't be read
            problem = str(exc)
        central = None  # the platform's key tables, when this environment's keys are there
        if self._keys_in_platform(project, env):
            try:
                central = self._keys_platform(env).call("list_key_tables")  # type: ignore[attr-defined]
            except Exception as exc:  # noqa: BLE001 - the first problem is kept and shown
                problem = problem or str(exc)
        return {"env": env, "local": local, "path": str(project.local_data / f"keys-{env}") if local else None,
                "workspace_id": cfg.get("keys_workspace_id", ""), "workspace_name": cfg.get("keys_workspace_name", ""),
                "lakehouse": self._keys_database(project, env) or keys_mod.KEYS_LAKEHOUSE,
                "platform": self._keys_in_platform(project, env), "moved_at": cfg.get("keys_moved_at", ""),
                "platform_available": self._keys_in_fabric(env),  # type: ignore[attr-defined]
                "shared": bool(self._keys_config().get("shared")),  # type: ignore[attr-defined]
                "key_tables": tables, "central_key_tables": central,
                "source_systems": summary["source_systems"], "system_types": list(keys_mod.SYSTEM_TYPES),
                "connection_fields": list(keys_mod.CONNECTION_FIELDS), "problem": problem,
                "errors": [x for x in summary["errors"] if x.startswith(("keys/", "source system"))]} \
            | (self._platform_sources_view(summary["source_systems"]) if platform else {})

    def _read_platform_sources(self) -> list[dict[str, Any]]:
        try:
            return self._catalog().call("list_sources")  # type: ignore[attr-defined]
        except NotSetUp:
            raise  # its own words say what to do; Finish or repair wouldn't help
        except LookupError as exc:
            raise LookupError(f"{exc} After an update, a platform admin runs Platform > Settings > Finish or repair.") from exc

    def _platform_sources_view(self, systems: list[dict[str, Any]]) -> dict[str, Any]:
        """Mark each of the project's source systems with the platform source it is (same code),
        and say where the two disagree on the id, which business keys and loaded rows depend on."""
        try:
            listed = self._read_platform_sources()
        except Exception as exc:  # noqa: BLE001 - the project's own sources still show
            return {"platform_sources": None, "platform_problem": f"The platform's sources couldn't be read: {exc}",
                    "source_problems": []}
        by_name = {p["name"]: p for p in listed}
        problems = []
        for s in systems:
            p = by_name.get(s["code"].lower())
            s["platform"] = {k: p.get(k) for k in ("name", "source_id", "code", "title", "owner", "system_type",
                                                    "description")} if p else None
            if p and p.get("source_id") is not None and p["source_id"] != s["id"]:
                problems.append(f"{s['code']} is id {p['source_id']} in the platform but {s['id']} in this project. "
                                "Rows already loaded keep this project's id; ask a platform admin which one stays.")
        codes = {s["code"].lower() for s in systems}
        return {"platform_sources": [p | {"read": p["name"] in codes} for p in listed], "platform_problem": None,
                "source_problems": problems}

    def meta_source_read(self, name: str, env: str = "dev") -> dict[str, Any]:
        """Start reading one of the platform's source systems: the project gets it with the
        platform's id, code and name, and its own connection in each environment."""
        project = self._project()
        src = next((p for p in self._read_platform_sources() if p["name"] == str(name).strip().lower()), None)
        if not src:
            raise ValueError(f"{name} isn't one of the platform's source systems")
        if any(s.code.lower() == src["name"] for s in project.source_systems):
            raise ValueError(f"This project already reads {src['code']}")
        clash = next((s for s in project.source_systems if s.id == src.get("source_id")), None)
        if clash:
            raise ValueError(f"id {clash.id} is {clash.code} in this project. Move sources to the platform first, "
                             "so every project uses the same ids.")
        system = {"id": src["source_id"], "code": src["code"], "name": src["title"], "system_type": src["system_type"],
                  "owner": src["owner"], "description": src["description"], "active": src["active"]}
        return self.meta_save_source_system(system, None, env)

    def meta_sources_move(self, env: str = "dev") -> dict[str, Any]:
        """Move sources to the platform: copy the project's own source systems into the platform's
        one list, keeping their ids (like Move keys). Connections stay in the project."""
        project = self._project()
        systems = [{k: v for k, v in s.to_dict().items() if k != "connections"} for s in project.source_systems]
        res = self._catalog().call("adopt_sources", systems=systems, project=project.root.name.lower())  # type: ignore[attr-defined]
        return {"moved": res["moved"], "already": res["already"], "conflicts": res["conflicts"],
                "keys": self.meta_keys(env, platform=True)}

    def meta_new_key_table(self, name: str, description: str = "", env: str = "dev") -> dict[str, Any]:
        project = self._project()
        name = name.strip().lower()
        if name in project.key_tables:
            raise ValueError(f"key table {name} already exists")
        if self._keys_in_platform(project, env):
            # One key system: the project uses a key table the platform has, it doesn't make its own.
            central = {t["name"] for t in self._keys_platform(env).call("list_key_tables")}  # type: ignore[attr-defined]
            if name not in central:
                raise GateError("save", [(f"{name} isn't one of the platform's key tables. Request it in "
                                         "Platform > Set up > Business keys, or pick one from the list.")])
        owner = ""
        try:
            owner = self.auth.signed_in_user() or ""  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001 - no signed-in user leaves the owner blank; logged
            _log.info("Signed-in user unknown; the key table's owner is left blank: %s", describe_error(exc))
        keys_mod.write_key_table(project.root, name, owner, description)
        return self.meta_keys(env)

    def meta_delete_key_table(self, name: str, env: str = "dev") -> dict[str, Any]:
        project = self._project()
        users = [e.name for e in project.entities.values() if name in [k["table"] for k in keys_mod.entity_keys(e)]]
        if users:
            raise GateError("save", [f"can't delete key table {name}: {', '.join(users)} use it"])
        jsonfile.unlink(project.key_tables[name].path, missing_ok=False)
        return self.meta_keys(env)

    def meta_key_lookup(self, table: str, value: str, env: str = "dev") -> dict[str, Any] | None:
        project = self._project()
        return keys_mod.lookup(self._keys_store(project, env), project.key_tables[table], value)

    def meta_save_source_system(self, system: dict[str, Any], original_id: int | None = None,
                                env: str = "dev") -> dict[str, Any]:
        project = self._project()
        new = keys_mod.source_system_from_dict(system)
        # A source the platform lists is described there, once for every project: only its
        # connections are the project's own.
        try:
            p = next((p for p in self._read_platform_sources() if p["name"] == new.code.lower()), None)
        except Exception:  # noqa: BLE001 - without the platform the project's own fields stand
            p = None
        if p:
            new.code, new.name, new.system_type = p["code"], p["title"], p["system_type"]
            new.owner, new.description, new.active = p["owner"], p["description"], p["active"]
        # original_id is the id being edited; without it this is a new source system.
        others = [s for s in project.source_systems if original_id is None or s.id != int(original_id)]
        if original_id is not None and new.id != int(original_id):
            raise ValueError("A source system's id never changes once it is saved")
        if any(s.id == new.id for s in others):
            raise ValueError(f"id {new.id} is already used by another source system")
        if any(s.code.upper() == new.code.upper() for s in others):
            raise ValueError(f"code {new.code} is already used by another source system")
        path = keys_mod.keys_dir(project.root) / keys_mod.SOURCE_SYSTEMS_FILE
        old = path.read_text(encoding="utf-8") if path.exists() else None
        keys_mod.write_source_systems(project.root, others + [new])
        project.reload()
        problems = [x for x in keys_mod.validate_keys(project) if x.startswith(("source system", "keys/source"))]
        if problems:
            if old is None:
                path.unlink()
            else:
                write_text(path, old)
            raise GateError("save", problems)
        return self.meta_keys(env)

    def meta_delete_source_system(self, id: int, env: str = "dev") -> dict[str, Any]:
        project = self._project()
        keys_mod.write_source_systems(project.root, [s for s in project.source_systems if s.id != int(id)])
        return self.meta_keys(env)

    def meta_keys_sync(self, env: str = "dev") -> dict[str, Any]:
        """Write the source system tables and create any missing key tables in the environment's LH_Keys."""
        project = self._project()
        errors = [x for x in validate(project, dt.date.today()) if x.startswith(("keys/", "source system"))]
        if errors:
            raise GateError("save", errors)
        return keys_mod.sync(project, self._keys_store(project, env, create=True))

    def meta_key_notebook(self, name: str, env: str = "dev") -> dict[str, Any]:
        """A template notebook for the entity whose first cell is the surrogate key MERGE."""
        project = self._project()
        e = project.entities[name]
        errors = [x for x in validate(project, dt.date.today()) if x.startswith(name + ":")]
        if errors:
            raise GateError("save", errors)
        if not keys_mod.entity_keys(e):
            raise ValueError(f"{name} has no [[keys]] block, so there is no key MERGE to start its notebook with")
        if db := self._keys_database(project, env):
            raise GateError("save", [(f"{env.title()}'s keys come from {db}, so a notebook that merges into LH_Keys "
                                     "would give rows keys the rest of the platform doesn't have. Run "
                                     f"{name} from Data mesh instead: its run takes the keys from {db}.")])
        src = project.entities[keys_mod.source_entity(e)]
        nb_name = f"nb_{src.layer}_to_{e.layer}_{e.table}"
        cells = keys_mod.template_cells(project, e, project.environments.get(env, {}).get("keys_workspace_name", ""))
        self.notebooks.save(nb_name, cells)  # type: ignore[attr-defined]
        return {"name": nb_name}
