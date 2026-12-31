"""The notebook's Engine picker (Preview), mixed into ``Service``.

Python (this PC) is the notebook's own kernel, as before: cells keep running through ``start_cell``.
Every other engine runs through one ``engines.sessions.SessionManager``:

- ``engine_catalog`` lists the engines (registry.py) and ``engine_connections`` the Databricks
  connections this PC has: connection profiles, and the Databricks CLI's own profiles. A
  connection is named by a key; its host and sign-in are always read here, never taken from the app.
- ``engine_prepare`` says what choosing an engine would do, starting nothing: the target and its
  state (reading a warehouse or cluster never starts it), what it bills, what a switch loses, whether
  the person must confirm, which cells it can't run, and an advisory risk check. The check never
  blocks; when it can't read something it says "couldn't run".
- ``engine_select`` opens the session in the background (a cluster can take minutes to start), with
  a ``RemoteAuthorization`` from the person's confirm or the profile's policy (ADR-003). Nothing here
  picks a remote engine on its own, and a cell an engine can't run is never moved to another one:
  the app offers "Run this cell on Python" for that one cell, which the person chooses.
- ``engine_profiles``, ``engine_discover``, ``engine_connection_save`` and ``engine_connection_remove``
  are Settings > Connections (Preview): the saved profiles, the CLIs' own profiles and connections,
  what a Databricks workspace offers (GETs only, so nothing starts or bills), and adding a CLI
  profile or connection to a profile by name. The host and sign-in are read from the CLI's file
  here; the app only names which one, so a profile never holds a host or secret the app made up.
- ``databricks_runs`` and ``databricks_run`` are Monitor > Databricks (Preview): recent job runs and
  Lakeflow pipeline updates, and one run's tasks and errors (engines/databricks_jobs.py). GETs only.
- ``databricks_billing`` is Optimize > Cost (Preview): DBUs billed, from system.billing.usage. It runs
  one query on a SQL warehouse, which may start and bill, so it first answers ``needs_confirm`` with the
  warehouse's state, and runs only with ``confirmed`` (a RemoteAuthorization for that warehouse).
  ``databricks_billing_last`` is the last read kept on this PC. With ``job_ids`` (jobs linked to a
  workload) the same confirmed session also reads those jobs' DBUs per run, for Compare platforms.
- ``snowflake_query_credits`` is Compare platforms for one workload (Preview): credits of the queries
  carrying a workload's query tag, worked out from QUERY_HISTORY. It runs one SELECT on a warehouse,
  which may resume and use credits, so it asks first exactly as ``databricks_billing`` does.
- ``databricks_sync_*`` is Workspaces > Databricks (Preview): folder pairs between this PC and a
  workspace folder (engines/databricks_workspace_sync.py). Compare only reads; push never overwrites a
  file changed in Databricks since the last sync and deletes only with ``confirm_deletes``.
- ``databricks_bundle_*`` is Source control > Bundles (Preview): validate, plan and deploy a Databricks
  Asset Bundle with the person's own Databricks CLI, as the connection's CLI profile
  (engines/databricks_bundles.py). Validate and plan change nothing; deploy plans again, stops if the
  plan changed, and needs the target's name typed for a plan that deletes or rebuilds, or for production.
- ``snowflake_check`` (Preview, SF-002) checks a Snowflake connection from a profile: sign-in, role,
  database, schema and warehouse, each with what to fix (engines/snowflake_remote.py). It sends no
  warehouse, so nothing resumes and no warehouse credits are used.
- ``snowpark_api_check`` (Preview, SF-007) is the Snowpark API compatibility check of one Python cell
  (snowpark_api.py): each Snowpark call, method and keyword it can place, against one pinned Snowpark
  version's signatures, and the calls that need Snowflake's own servers. It reads the code only.
- ``snowflake_objects`` and ``snowflake_object`` are Workspaces > Snowflake (Preview, SF-004): a page of
  databases, schemas, tables or views, and one table's or view's details and columns, with SHOW as the
  connection's role (engines/snowflake_objects.py). No warehouse is sent, so nothing resumes.
- ``snowflake_history`` (Monitor > Snowflake, SF-005) and ``snowflake_credits`` (Optimize > Cost, SF-006)
  run one query on a warehouse, which resumes and uses credits. Without ``confirmed`` nothing runs: the
  answer is ``needs_confirm`` with the warehouse's state from SHOW WAREHOUSES (no warehouse used). With
  it, the query runs under a confirmed RemoteAuthorization for that account and warehouse, unless the
  profile's execution policy refuses (``never``) or already allows the Snowflake SQL engine.
- ``snowflake_tasks`` and ``snowflake_dynamic_tables`` are Monitor > Snowflake's Tasks and Dynamic tables
  (Preview): SHOW as the connection's role, no warehouse. ``snowflake_task_runs``, ``snowflake_refreshes``
  and ``snowflake_loads`` read their histories with one SELECT on the warehouse, confirmed like
  ``snowflake_history`` (engines/snowflake_monitor.py). None of them runs, resumes or refreshes anything.
- ``engine_start_cell`` and ``engine_poll_cell`` run one cell at a time per notebook, like
  ``start_cell`` and ``poll_cell``; ``engine_cancel`` and ``engine_close`` stop them.

The choice lasts while the app is open. Sessions close when the notebook goes back to Python
(this PC), when it closes, or when the app quits.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from . import connprofiles, redact
from .engines import authorization as auth
from .engines import registry
from .engines.capabilities import check_cell
from .engines.contract import CellRequest, SessionConfig
from .engines.sessions import SessionManager, SwitchNeeded

METHODS = {"engine_catalog", "engine_connections", "engine_prepare", "engine_select", "engine_state",
           "engine_start_cell", "engine_poll_cell", "engine_cancel", "engine_close",
           "engine_profiles", "engine_discover", "engine_connection_save", "engine_connection_remove",
           "databricks_runs", "databricks_run", "databricks_billing", "databricks_billing_last",
           "databricks_sync_pairs", "databricks_sync_pair_save", "databricks_sync_pair_remove", "databricks_sync_compare",
           "databricks_sync_push", "databricks_sync_pull",
           "databricks_bundle_targets", "databricks_bundle_validate", "databricks_bundle_plan", "databricks_bundle_deploy",
            "snowflake_check", "connection_check", "databricks_catalog", "databricks_catalog_item", "databricks_compute",
           "databricks_job_validate", "databricks_job_create", "databricks_job_run", "databricks_jobs_named",
           "snowflake_query_credits", "snowpark_api_check",
            "snowflake_objects", "snowflake_object", "access_platform_grants", "snowflake_history", "snowflake_credits",
            "snowflake_tasks", "snowflake_dynamic_tables", "snowflake_task_runs", "snowflake_refreshes", "snowflake_loads",
            "snowflake_warehouses"}
# One JobAuthoring per workspace and sign-in for the life of the process. Each confirmed call makes its own
# grant (authorization.confirmed), so the single-use step is the app's confirm dialog with its busy guard,
# as for every confirmed action; JobAuthoring's spent set only stops one grant object being used twice.
_JOB_AUTHORING: dict[str, Any] = {}
_JOB_AUTHORING_LOCK = threading.Lock()
# Answered at once even while a cell or a session start runs (server.QUICK).
QUICK = {"engine_state", "engine_poll_cell", "engine_cancel"}

KERNEL = "local-python"          # the notebook's own kernel; runs through start_cell, not here
BILLS = {"databricks_dbu": "bills DBUs", "fabric_capacity": "uses Fabric capacity",
         "snowflake_credits": "uses Snowflake credits", "none": ""}
# Engines with an adapter that the notebook's engine menu doesn't offer yet, and why. The menu picks
# Databricks connections only, so it lists these as planned, and choosing one is refused here.
NOT_IN_PICKER = {"snowflake-sql": "Read-only SQL cells on a Snowflake warehouse are built, and choosing "
                                  "them for a notebook comes when the engine menu lists Snowflake connections."}
_MAGIC = re.compile(r"^\s*(%%sql|%sql)[^\n]*\n?", re.IGNORECASE)
_WRITES = re.compile(r"\b(INSERT|UPDATE|DELETE|MERGE|CREATE|DROP|ALTER|TRUNCATE|OPTIMIZE|VACUUM)\b|"
                     r"\.(saveAsTable|insertInto|save)\(|\.write\b", re.IGNORECASE)


def cell_request(source: str) -> CellRequest:
    """The engine request for a cell's source: %%sql (or Databricks' %sql) is Spark SQL without its
    magic line; Python that uses ``spark`` is PySpark; anything else is Python."""
    first = source.lstrip().split("\n", 1)[0].strip()
    if re.match(r"^%%sql\b", first, re.IGNORECASE) or first.lower() == "%sql":
        return CellRequest(_MAGIC.sub("", source.lstrip(), count=1), "sql", "spark")
    return CellRequest(source, "pyspark" if re.search(r"\bspark\b", source) else "python")


_COMPUTE_ID = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_NAME_TEXT = re.compile(r"^[^\x00-\x1f\x7f]{1,255}$")


def _pickable(desc: Any) -> None:
    """Refuse an engine the notebook can't choose in this version, saying what's planned."""
    if not desc.adapter:
        raise ValueError(f"{desc.label} can't run cells in this version. {desc.planned}")
    if desc.id in NOT_IN_PICKER:
        raise ValueError(f"{desc.label} can't be chosen for a notebook in this version. {NOT_IN_PICKER[desc.id]}")


def _connection_view(profile_id: str, c: dict[str, Any]) -> dict[str, Any]:
    """One connection of a profile as Settings shows it: where it points and how it signs in."""
    cred = c.get("credential") or {}
    compute = c.get("compute") or {}
    return {"id": c.get("id", ""), "platform": c.get("platform", ""), "label": c.get("label", ""),
            "key": f"profile:{profile_id}:{c.get('id', '')}" if c.get("platform") == "databricks" else "",
            "host": c.get("host", ""), "account": c.get("account", ""), "method": cred.get("method", ""),
            "cli": cred.get("profile") or cred.get("connection") or "",
            "warehouse_id": compute.get("warehouse_id", "") or c.get("warehouse", ""),
            "cluster_id": compute.get("cluster_id", ""), "catalog": c.get("catalog", "") or c.get("database", ""),
            "schema": c.get("schema", ""), "role": c.get("role", ""), "user": c.get("user", "")}


def _kind_for(conns: list[dict[str, Any]]) -> str:
    """The profile kind its connections make: none is local, one platform is that one, more is hybrid."""
    used = {c.get("platform") for c in conns}
    return "local" if not used else (used.pop() if len(used) == 1 else "hybrid")  # type: ignore[return-value]


def _new_id(existing: set[str]) -> str:
    while True:
        pid = "p-" + uuid.uuid4().hex[:12]
        if pid not in existing:
            return pid


class _Job:
    """A session start or one cell, running in its own thread; polls read it."""

    def __init__(self, status: str = "running") -> None:
        self.status = status
        self.result: dict[str, Any] = {}
        self.error = ""
        self.notes: list[str] = []
        self.started = time.monotonic()
        self.done = threading.Event()


def _with_notes(out: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    """``out`` with ``notes`` (a session that couldn't be closed, say) when there are any."""
    return out | {"notes": list(notes)} if notes else out


class EnginesMixin:
    _engines_lock = threading.Lock()

    # ---- state

    def _engine_manager(self) -> SessionManager:
        with self._engines_lock:
            if getattr(self, "_engines", None) is None:
                self._engines = SessionManager(self._engine_adapter)
                self._engine_jobs: dict[str, _Job] = {}
                self._engine_cells: dict[str, _Job] = {}
                self._engine_choice: dict[str, dict[str, Any]] = {}
            return self._engines

    def _engine_adapter(self, engine_id: str) -> Any:
        if engine_id == registry.FABRIC_SPARK.id:
            from .engines.fabric_spark import FabricSparkAdapter
            from .auth import FABRIC_SCOPES
            refreshed = getattr(self, "_refreshed", None)  # Service's: a new token after a 401, when it can
            return FabricSparkAdapter(token=lambda: self.auth.fabric_token(),  # type: ignore[attr-defined]
                                      refresh=refreshed(FABRIC_SCOPES) if callable(refreshed) else None)
        return registry.adapter(engine_id)

    def _profiles(self) -> connprofiles.ProfileStore:
        from .service import data_dir
        root = Path(data_dir()) / "profiles"
        root.mkdir(parents=True, exist_ok=True)
        return connprofiles.ProfileStore(root)

    # ---- what there is

    def engine_catalog(self) -> dict[str, Any]:
        """Every engine, with what bills and whether it can run cells in this version."""
        out = registry.catalog()
        for e in out["engines"]:
            e["bills"] = BILLS.get(e.get("billing", "none"), "")
            e["kernel"] = e["id"] == KERNEL
            if e["id"] in NOT_IN_PICKER:
                e["adapter"], e["planned"] = False, NOT_IN_PICKER[e["id"]]
        return out

    def engine_connections(self) -> dict[str, Any]:
        """Databricks connections on this PC: saved connection profiles, then the Databricks CLI's
        profiles. Hosts and compute IDs only; no secret ever leaves here."""
        found: list[dict[str, Any]] = []
        store = self._profiles()
        for p in store.list():
            try:
                profile = store.load(str(p["id"]))
            except connprofiles.ProfileError:
                continue
            for c in profile.get("connections") or []:
                if c.get("platform") != "databricks":
                    continue
                found.append(self._connection_row(f"profile:{profile['id']}:{c['id']}",
                                                  f"{profile.get('name') or profile['id']} · {c.get('label') or c['id']}",
                                                  "profile", c, profile.get("execution") or {}))
        cli = connprofiles.databricks_cli_profiles()
        for entry in cli.get("profiles") or []:
            if not entry.get("host"):
                continue
            conn = connprofiles.connection_from_cli_profile(entry)
            row = self._connection_row(f"cli:{entry['name']}", f"{entry['name']} (Databricks CLI)", "cli", conn, {})
            row["warning"] = entry.get("warning", "")
            found.append(row)
        return {"connections": found, "cli_config": cli.get("path", "")}

    @staticmethod
    def _connection_row(key: str, label: str, source: str, conn: dict[str, Any], execution: dict[str, Any]) -> dict[str, Any]:
        compute = conn.get("compute") or {}
        return {"key": key, "label": label, "source": source, "host": conn.get("host", ""),
                "warehouse_id": compute.get("warehouse_id", ""), "cluster_id": compute.get("cluster_id", ""),
                "catalog": conn.get("catalog", ""), "schema": conn.get("schema", ""),
                "remote_compute": execution.get("remote_compute", "ask")}

    def _connection(self, key: str) -> tuple[dict[str, Any], dict[str, Any], str]:
        """(connection, execution policy, profile name) for a key from engine_connections."""
        if key.startswith("cli:"):
            name = key[4:]
            entry = next((p for p in connprofiles.databricks_cli_profiles().get("profiles") or []
                          if p.get("name") == name), None)
            if entry is None:
                raise ValueError(f"There's no Databricks CLI profile {name!r} on this PC.")
            return connprofiles.connection_from_cli_profile(entry), {}, f"cli:{name}"
        parts = key.split(":", 2)
        if len(parts) != 3 or parts[0] != "profile":
            raise ValueError("Pick a connection from the list.")
        profile = self._profiles().load(parts[1])
        conn = next((c for c in profile.get("connections") or [] if c.get("id") == parts[2]), None)
        if conn is None:
            raise ValueError(f"The profile {profile.get('name')!r} has no connection {parts[2]!r}.")
        return conn, profile.get("execution") or {}, str(profile.get("name") or profile["id"])

    # ---- Settings > Connections (Preview)

    def engine_profiles(self) -> dict[str, Any]:
        """The saved profiles with their connections, which one is active, and the Databricks CLI's
        profiles and Snowflake CLI's connections that could be added. References only: hosts,
        accounts, compute IDs and CLI names. Read-only and offline."""
        store = self._profiles()
        active = store.active()
        rows: list[dict[str, Any]] = []
        listed = store.list()
        if not any(p.get("id") == "default" for p in listed):
            listed.insert(0, {"id": "default"})
        for p in listed:
            pid = str(p.get("id") or "")
            try:
                profile = store.load(pid)
            except connprofiles.ProfileError as exc:
                rows.append({"id": pid, "name": str(p.get("name") or pid), "kind": "", "active": pid == active,
                             "connections": [], "problems": exc.problems})
                continue
            rows.append({"id": profile["id"], "name": profile.get("name") or profile["id"], "kind": profile.get("kind", ""),
                         "active": profile["id"] == active, "problems": [],
                         "connections": [_connection_view(profile["id"], c) for c in profile.get("connections") or []]})
        databricks = connprofiles.databricks_cli_profiles()
        snowflake = connprofiles.snowflake_cli_connections()
        return {"profiles": rows, "active": active,
                "databricks_cli": {k: databricks.get(k) for k in ("path", "found", "profiles", "error") if k in databricks},
                "snowflake_cli": {k: snowflake.get(k) for k in ("path", "found", "default", "connections", "notes", "error")
                                  if k in snowflake}}

    def _discovery_client(self, connection: dict[str, Any]) -> Any:
        from .engines import databricks_auth, databricks_sql
        return databricks_sql.Client(databricks_auth.provider_for(connection))

    def engine_discover(self, connection: str, catalogs: bool = True) -> dict[str, Any]:
        """What a Databricks workspace offers you: who you're signed in as, warehouses, clusters and
        whether Databricks Connect can use each, and Unity Catalog. Every request is a GET, so
        nothing starts and nothing bills DBUs. ``connection`` is a key from engine_connections."""
        from .engines import databricks_auth, databricks_discovery
        conn, _, _ = self._connection(connection)
        try:
            client = self._discovery_client(conn)
        except databricks_auth.DatabricksAuthError as exc:
            return {"schema": databricks_discovery.SCHEMA, "host": conn.get("host", ""), "signed_in": False,
                    "parts": {}, "suggested": {"warehouse_id": "", "cluster_id": ""},
                    "error": redact.secrets(str(exc))}
        return redact.walk(databricks_discovery.Discovery(client, catalogs=bool(catalogs)).run())

    def _catalog_browser(self, connection: str) -> Any:
        from .engines import databricks_catalog
        conn, _, _ = self._connection(connection)
        if not conn.get("host"):
            raise ValueError("That connection isn't a Databricks workspace connection. Pick a Databricks workspace above.")
        return databricks_catalog.Browser(self._discovery_client(conn))

    def databricks_catalog(self, connection: str, kind: str = "catalogs", catalog: str = "", schema: str = "") -> dict[str, Any]:
        """Workspaces > Databricks > Catalog (DBX-002): the workspace's catalogs, a catalog's schemas, or a
        schema's tables (views included) or volumes, from the Unity Catalog API with your sign-in. Every
        request is a GET: nothing starts and nothing bills DBUs. ``connection`` is a key from engine_connections."""
        from .engines import databricks_auth, databricks_catalog
        if kind not in ("catalogs", "schemas", "tables", "volumes"):
            raise ValueError("kind is catalogs, schemas, tables or volumes.")
        try:
            browser = self._catalog_browser(connection)
        except databricks_auth.DatabricksAuthError as exc:
            return {"schema": databricks_catalog.SCHEMA, "where": databricks_catalog.WORKSPACE, "ok": False,
                    "signed_in": False, "status": None, "error": redact.secrets(str(exc))}
        out = (browser.catalogs() if kind == "catalogs" else browser.schemas(catalog) if kind == "schemas"
               else browser.tables(catalog, schema) if kind == "tables" else browser.volumes(catalog, schema))
        return redact.walk(out)

    def databricks_catalog_item(self, connection: str, catalog: str, schema: str, name: str,
                                volume: bool = False) -> dict[str, Any]:
        """One table's or view's owner, location and columns, or one volume's owner, path and top-level
        files, read with GETs only (DBX-002)."""
        from .engines import databricks_auth, databricks_catalog
        try:
            browser = self._catalog_browser(connection)
        except databricks_auth.DatabricksAuthError as exc:
            return {"schema": databricks_catalog.SCHEMA, "where": databricks_catalog.WORKSPACE, "ok": False,
                    "signed_in": False, "status": None, "error": redact.secrets(str(exc))}
        if volume:
            return redact.walk(browser.volume(catalog, schema, name))
        parts = (databricks_catalog.check_part(p, w) for p, w in ((catalog, "catalog"), (schema, "schema"), (name, "table")))
        return redact.walk(browser.columns(".".join(databricks_catalog.quote_part(p) for p in parts)))

    def databricks_compute(self, connection: str) -> dict[str, Any]:
        """Workspaces > Databricks > Compute (DBX-005): the workspace's all-purpose clusters and SQL
        warehouses, with whether Databricks Connect can use each cluster. Every request is a GET:
        nothing starts, stops or changes, and nothing bills DBUs."""
        from .engines import databricks_auth, databricks_compute
        conn, _, _ = self._connection(connection)
        if not conn.get("host"):
            raise ValueError("That connection isn't a Databricks workspace connection. Pick a Databricks workspace above.")
        try:
            client = self._discovery_client(conn)
        except databricks_auth.DatabricksAuthError as exc:
            return {"schema": databricks_compute.SCHEMA, "host": conn.get("host", ""), "signed_in": False,
                    "parts": {}, "started": False, "error": redact.secrets(str(exc))}
        return redact.walk(databricks_compute.Compute(client).run())

    # ---- Workspaces > Databricks > Jobs (DBX-003, Preview)

    def _job_authoring(self, connection: str) -> Any:
        """The one JobAuthoring for this connection's workspace and sign-in, kept for the life of the
        process (module scope). Each confirmed call brings a fresh grant, so the confirm the person makes
        once is the app's dialog, not this cache."""
        conn, _, _ = self._connection(connection)
        if not conn.get("host"):
            raise ValueError("That connection isn't a Databricks workspace connection. Pick a Databricks workspace above.")
        cred = conn.get("credential") or {}
        key = hashlib.sha256(json.dumps([conn.get("host", ""), cred], sort_keys=True).encode()).hexdigest()  # no credential value kept
        with _JOB_AUTHORING_LOCK:
            found = _JOB_AUTHORING.get(key)
            if found is None:
                found = self._make_job_authoring(conn)
                _JOB_AUTHORING[key] = found
        return found

    def _make_job_authoring(self, conn: dict[str, Any]) -> Any:
        from .engines import databricks_auth, databricks_job_authoring
        return databricks_job_authoring.JobAuthoring.for_tokens(databricks_auth.provider_for(conn))

    def _job_who(self) -> str:
        signer = getattr(self, "_auth", None)
        return (signer.signed_in_user() if signer is not None else "") or "this PC's user"

    @staticmethod
    def _job_spec(spec: str) -> Any:
        """The spec as the person pasted it, read here so a JSON mistake names its line and column."""
        from .engines import databricks_job_authoring as ja
        if not isinstance(spec, str):
            raise ValueError("Paste the job spec as JSON text.")
        if len(spec.encode("utf-8")) > ja.MAX_BODY:
            raise ValueError("The spec is larger than any job spec Databricks takes. Nothing was sent.")
        try:
            return json.loads(spec)
        except json.JSONDecodeError as exc:
            raise ja.JobSpecError([f"The spec isn't valid JSON ({exc.msg} at line {exc.lineno}, column {exc.colno}). Fix it, then validate again."]) from None

    def databricks_job_validate(self, spec: str) -> dict[str, Any]:
        """Check a Jobs API 2.2 spec on this PC, and say what Create would send. Sends nothing."""
        from .engines import databricks_job_authoring as ja
        try:
            parsed = self._job_spec(spec)
        except ja.JobSpecError as exc:
            return {"ok": False, "sent": False, "problems": exc.problems, "error": str(exc)}
        checked = ja.validate_job(parsed)
        if not checked["ok"]:
            return checked | {"sent": False}
        return ja.plan_create(parsed) | {"tasks": checked["tasks"], "scheduled": checked["scheduled"],
                                         "name": str(parsed["name"])}

    @staticmethod
    def _job_failed(exc: Exception) -> dict[str, Any]:
        from .engines import databricks_job_authoring as ja
        out: dict[str, Any] = {"ok": False, "error": redact.secrets(str(exc)), "maybe_done": False, "status": None}
        if isinstance(exc, ja.JobSpecError):
            out["problems"] = exc.problems
        if isinstance(exc, ja.JobsError):
            out |= {"maybe_done": exc.maybe_done, "status": exc.status, "idempotency_token": exc.idempotency_token}
        return out

    def databricks_job_create(self, connection: str, spec: str, confirmed: bool = False) -> dict[str, Any]:
        """Create the job, paused (POST jobs/create), once. Only with ``confirmed``, which the app sends
        from its own confirm dialog; the spec is checked first, so a bad one never spends the confirm."""
        from .engines import authorization, databricks_auth, databricks_job_authoring as ja
        try:
            parsed = self._job_spec(spec)
            jobs = self._job_authoring(connection)
            grant = authorization.confirmed(ja.CREATE_ENGINE, jobs.host, self._job_who()) if confirmed else None
            return redact.walk(jobs.create_job(parsed, grant))
        except (ja.JobSpecError, ja.JobsError, authorization.RemoteNotAuthorized, databricks_auth.DatabricksAuthError) as exc:
            return self._job_failed(exc)

    def databricks_job_run(self, connection: str, job_id: str, confirmed: bool = False,
                           idempotency_token: str = "") -> dict[str, Any]:
        """Start one run of the job (POST jobs/run-now), once, with an idempotency token. Only with
        ``confirmed``, from the app's confirm dialog. The run bills DBUs."""
        from .engines import authorization, databricks_auth, databricks_job_authoring as ja
        try:
            jobs = self._job_authoring(connection)
            grant = authorization.confirmed(ja.RUN_ENGINE, jobs.host, self._job_who()) if confirmed else None
            # Not redact.walk: it removes any key named like a token, and the idempotency token is no
            # secret (it only stops a second run). Every value here was checked by run_now's patterns.
            return jobs.run_now(str(job_id), grant, str(idempotency_token or ""))
        except (ja.JobsError, authorization.RemoteNotAuthorized, databricks_auth.DatabricksAuthError) as exc:
            return self._job_failed(exc)

    def databricks_jobs_named(self, connection: str, name: str) -> dict[str, Any]:
        """The workspace's jobs called ``name`` (GET jobs/list): what to check after Create may have
        happened without an answer."""
        from .engines import databricks_auth, databricks_sql
        try:
            rows = self._job_authoring(connection).jobs_named(str(name)[:4096])
        except (databricks_auth.DatabricksAuthError, databricks_sql.DatabricksError) as exc:
            return {"ok": False, "error": redact.secrets(str(exc)), "jobs": []}
        return redact.walk({"ok": True, "jobs": rows})

    def snowflake_check(self, connection: str) -> dict[str, Any]:
        """Check a Snowflake connection (a ``profile:<id>:<connection>`` key) field by field: sign-in,
        role, database, schema, warehouse. Metadata only: no warehouse is resumed."""
        from .engines import snowflake_remote
        conn, _, _ = self._connection(connection)
        if conn.get("platform") != "snowflake":
            raise ValueError("That connection isn't a Snowflake connection.")
        return redact.walk(snowflake_remote.check_connection(conn))

    def snowpark_api_check(self, code: str) -> dict[str, Any]:
        """The Snowpark API compatibility check of one Python cell's code. Reads the code only: nothing
        is executed and nothing reaches Snowflake."""
        from . import snowpark_api
        return snowpark_api.check(str(code))

    # ---------- Snowflake objects, query history and credits (SF-004, SF-005, SF-006; Preview) ----------

    def _snowflake_connection(self, connection: str) -> tuple[dict[str, Any], dict[str, Any], str]:
        conn, policy, profile = self._connection(connection)
        if conn.get("platform") != "snowflake":
            raise ValueError("That connection isn't a Snowflake connection.")
        return conn, policy, profile

    def _snowflake_client(self, connection: dict[str, Any]) -> Any:
        """The SQL API client for a Snowflake connection; tests replace it with a fake."""
        from .engines import snowflake_auth, snowflake_remote
        return snowflake_remote.Client(snowflake_auth.provider_for(connection))

    def snowflake_objects(self, connection: str, kind: str = "databases", database: str = "", schema: str = "",
                          prefix: str = "", after: str = "", limit: int = 200) -> dict[str, Any]:
        """A page of the databases, schemas, tables or views the connection's role sees (SHOW, no warehouse).
        ``after`` is the previous page's ``next``; ``prefix`` is STARTS WITH, so it is case sensitive."""
        from .engines import snowflake_auth, snowflake_objects, snowflake_remote
        if kind not in ("databases", "schemas", "tables", "views"):
            raise ValueError("Ask for databases, schemas, tables or views.")
        conn, _, _ = self._snowflake_connection(connection)
        try:
            browser = snowflake_objects.Browser(conn, self._snowflake_client(conn))
            if kind == "databases":
                page = browser.databases(prefix, after, int(limit))
            elif kind == "schemas":
                page = browser.schemas(database, prefix, after, int(limit))
            else:
                page = getattr(browser, kind)(database, schema, prefix, after, int(limit))
        except (snowflake_auth.SnowflakeAuthError, snowflake_remote.SnowflakeError) as exc:
            return {"ok": False, "kind": kind, "items": [], "next": "", "error": redact.secrets(str(exc))}
        return redact.walk(page | {"ok": True})

    def snowflake_warehouses(self, connection: str) -> dict[str, Any]:
        """Workspaces > Snowflake > Compute: the warehouses the connection's role sees, from SHOW
        WAREHOUSES as that role, with no warehouse: nothing resumes and no warehouse credits are used.
        Read only: nothing here starts, stops or changes a warehouse."""
        from .engines import snowflake_auth, snowflake_compute, snowflake_remote
        conn, _, _ = self._snowflake_connection(connection)
        try:
            out = snowflake_compute.warehouses(conn, self._snowflake_client(conn))
        except (snowflake_auth.SnowflakeAuthError, snowflake_remote.SnowflakeError) as exc:
            return {"ok": False, "items": [], "error": redact.secrets(str(exc))}
        return redact.walk(out | {"ok": True})

    def access_platform_grants(self, databricks: str = "", databricks_objects: list[Any] | None = None,
                               snowflake: str = "", snowflake_objects: list[Any] | None = None) -> dict[str, Any]:
        """OneLake > Access > Databricks and Snowflake (PB-146, Preview): who holds grants on these Unity Catalog
        and Snowflake objects, read with each connection (keys from engine_connections). Read only: GETs on the
        Unity Catalog permissions API and SHOW GRANTS with no warehouse. Nothing is granted or revoked."""
        from . import grants_review
        from .engines import databricks_auth, snowflake_auth
        from .engines import snowflake_objects as sf_objects
        if not (databricks and databricks_objects) and not (snowflake and snowflake_objects):
            raise ValueError("Choose a Databricks or Snowflake connection and name at least one object to review.")
        parts: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []
        if databricks and databricks_objects:
            conn, _, _ = self._connection(databricks)
            label = str(conn.get("name") or conn.get("host") or databricks)
            try:
                if not conn.get("host"):
                    raise ValueError("That connection isn't a Databricks workspace connection. Choose another in "
                                     "Settings > Connections.")
                client = self._discovery_client(conn)
            except (databricks_auth.DatabricksAuthError, ValueError) as exc:
                failed.append({"platform": "databricks", "connection": label, "error": redact.secrets(str(exc))})
            else:
                parts.append(grants_review.databricks(client, databricks_objects, connection=label))
        if snowflake and snowflake_objects:
            conn, _, _ = self._snowflake_connection(snowflake)
            label = str(conn.get("name") or conn.get("account") or snowflake)
            try:
                browser = sf_objects.Browser(conn, self._snowflake_client(conn))
            except snowflake_auth.SnowflakeAuthError as exc:
                failed.append({"platform": "snowflake", "connection": label, "error": redact.secrets(str(exc))})
            else:
                parts.append(grants_review.snowflake(browser, snowflake_objects, connection=label))
        return redact.walk(grants_review.review(parts) | {"not_signed_in": failed})

    def snowflake_object(self, connection: str, database: str, schema: str, name: str, view: bool = False,
                         offset: int = 0, limit: int = 200) -> dict[str, Any]:
        """One table's (or, with ``view``, one view's) SHOW row and a page of its columns. No warehouse."""
        from .engines import snowflake_auth, snowflake_objects, snowflake_remote
        conn, _, _ = self._snowflake_connection(connection)
        try:
            browser = snowflake_objects.Browser(conn, self._snowflake_client(conn))
            columns = browser.columns(database, schema, name, view=bool(view), offset=int(offset), limit=int(limit))
            listed = (browser.views if view else browser.tables)(columns["database"], columns["schema_name"],
                                                                  columns["table"], "", snowflake_objects.MAX_PAGE)
        except (snowflake_auth.SnowflakeAuthError, snowflake_remote.SnowflakeError) as exc:
            return {"ok": False, "error": redact.secrets(str(exc))}
        row: dict[str, Any] = next((r for r in listed["items"] if r.get("name") == columns["table"]), {})
        return redact.walk({"ok": True, "kind": "view" if view else "table", "object": row, "columns": columns})

    def _snowflake_warehouse(self, conn: dict[str, Any], warehouse: str) -> dict[str, Any]:
        """The warehouse a read would run on, from SHOW WAREHOUSES (no warehouse used, nothing resumes):
        its state, size and auto-suspend in seconds. ``error`` when it couldn't be read."""
        from .engines import snowflake_auth, snowflake_remote
        out: dict[str, Any] = {"name": warehouse}
        try:
            client = self._snowflake_client(conn)
            found = snowflake_remote.rows(client.statement(f"SHOW WAREHOUSES LIKE {snowflake_remote._literal(warehouse)}",
                                                           role=str(conn.get("role") or "")))
        except (snowflake_auth.SnowflakeAuthError, snowflake_remote.SnowflakeError) as exc:
            return out | {"error": redact.secrets(str(exc))}
        row = snowflake_remote._find(found, warehouse)
        if not row:
            return out | {"error": f"Warehouse {warehouse} doesn't exist, or the role can't use it."}
        suspend = str(row.get("auto_suspend") or "")
        return out | {"name": str(row.get("name") or warehouse), "state": str(row.get("state") or "").lower(),
                      "size": str(row.get("size") or ""),
                      "auto_suspend": int(suspend) if suspend.isdigit() else None}

    def _snowflake_read(self, connection: str, confirmed: bool, run: Any, remembered: bool = False) -> dict[str, Any]:
        """A Snowflake read that runs on the connection's warehouse: the profile's execution policy first
        ("never" refuses, "policy" with the Snowflake SQL engine allowed runs), then the person's confirm.
        Without either, nothing is sent but SHOW WAREHOUSES, and the answer is ``needs_confirm``.
        ``remembered`` says the confirm came from a ticked "Don't ask again", not a fresh click, and the
        audit line says so."""
        from .engines import snowflake_auth, snowflake_remote
        from .engines.contract import Unsupported
        from .engines.snowflake_warehouse import SNOWFLAKE_SQL, target_for
        conn, policy, profile = self._snowflake_connection(connection)
        warehouse = str(conn.get("warehouse") or "")
        about = {"account": str(conn.get("account") or ""), "role": str(conn.get("role") or ""),
                 "database": str(conn.get("database") or ""), "warehouse": {"name": warehouse}}
        if not warehouse:
            return about | {"ok": False, "error": "This Snowflake connection has no warehouse. Pick one for it in Settings > Connections."}
        target = target_for(conn, warehouse)
        try:
            standing = auth.from_policy(policy, profile, SNOWFLAKE_SQL.id, target)
        except auth.RemoteNotAuthorized as exc:
            return about | {"ok": False, "refused": True, "error": str(exc)}
        if standing is None and not confirmed:
            return about | {"needs_confirm": True, "warehouse": self._snowflake_warehouse(conn, warehouse)}
        signer = getattr(self, "_auth", None)
        who = signer.signed_in_user() or "" if signer is not None and hasattr(signer, "signed_in_user") else ""
        by = (who or "this PC's user") + (" (remembered choice)" if remembered else "")
        authorization = standing or auth.confirmed(SNOWFLAKE_SQL.id, target, by)
        try:
            result = run(conn, authorization, self._snowflake_client(conn))
        except (snowflake_auth.SnowflakeAuthError, snowflake_remote.SnowflakeError, Unsupported) as exc:
            return about | {"ok": False, "error": redact.secrets(str(exc))}
        return redact.walk(about | result | {"ok": True, "read_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})

    def snowflake_history(self, connection: str, hours: int = 24, confirmed: bool = False,
                          remembered: bool = False) -> dict[str, Any]:
        """Your own queries of the last ``hours`` (QUERY_HISTORY_BY_USER), newest first. It runs on the
        connection's warehouse, so without ``confirmed`` (or a policy that allows it) nothing runs.
        ``remembered`` marks a confirm from "Don't ask again" in the audit line."""
        from .engines import snowflake_history
        hours = int(hours)
        snowflake_history._bounded(hours, 1, snowflake_history.MAX_HOURS, "The time window in hours")
        return self._snowflake_read(connection, bool(confirmed), lambda conn, authorization, client:
                                    snowflake_history.query_history(conn, authorization, hours=hours, client=client),
                                    remembered=bool(remembered))

    def _snowflake_show(self, connection: str, read: Any) -> dict[str, Any]:
        """A Monitor > Snowflake list read with SHOW as the connection's role, with no warehouse."""
        from .engines import snowflake_auth, snowflake_remote
        conn, _, _ = self._snowflake_connection(connection)
        try:
            out = read(conn, self._snowflake_client(conn))
        except (snowflake_auth.SnowflakeAuthError, snowflake_remote.SnowflakeError) as exc:
            return {"ok": False, "items": [], "error": redact.secrets(str(exc))}
        return redact.walk(out | {"ok": True, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})

    def snowflake_tasks(self, connection: str) -> dict[str, Any]:
        """Monitor > Snowflake > Tasks (Preview): every task the role sees, from SHOW TASKS. No warehouse,
        and never a task's SQL."""
        from .engines import snowflake_monitor
        return self._snowflake_show(connection, snowflake_monitor.tasks)

    def snowflake_dynamic_tables(self, connection: str) -> dict[str, Any]:
        """Monitor > Snowflake > Dynamic tables (Preview): SHOW DYNAMIC TABLES. No warehouse."""
        from .engines import snowflake_monitor
        return self._snowflake_show(connection, snowflake_monitor.dynamic_tables)

    def snowflake_task_runs(self, connection: str, hours: int = 24, confirmed: bool = False,
                            remembered: bool = False) -> dict[str, Any]:
        """Task runs of the last ``hours`` (TASK_HISTORY): one SELECT on the connection's warehouse, so
        nothing runs without ``confirmed`` or a policy that allows it."""
        from .engines import snowflake_monitor
        hours = snowflake_monitor._hours(int(hours))
        return self._snowflake_read(connection, bool(confirmed), lambda conn, authorization, client:
                                    snowflake_monitor.task_runs(conn, authorization, client, hours),
                                    remembered=bool(remembered))

    def snowflake_refreshes(self, connection: str, hours: int = 24, confirmed: bool = False,
                            remembered: bool = False) -> dict[str, Any]:
        """Dynamic table refreshes of the last ``hours`` (DYNAMIC_TABLE_REFRESH_HISTORY), as task runs are."""
        from .engines import snowflake_monitor
        hours = snowflake_monitor._hours(int(hours))
        return self._snowflake_read(connection, bool(confirmed), lambda conn, authorization, client:
                                    snowflake_monitor.refreshes(conn, authorization, client, hours),
                                    remembered=bool(remembered))

    def snowflake_loads(self, connection: str, table: str, hours: int = 24, confirmed: bool = False,
                        remembered: bool = False) -> dict[str, Any]:
        """COPY INTO and Snowpipe loads into ``table`` (DATABASE.SCHEMA.TABLE) of the last ``hours``
        (COPY_HISTORY), as task runs are."""
        from .engines import snowflake_monitor
        hours = snowflake_monitor._hours(int(hours))
        snowflake_monitor.table_literal(table)   # refuses a name it can't read before anything is sent
        return self._snowflake_read(connection, bool(confirmed), lambda conn, authorization, client:
                                    snowflake_monitor.loads(conn, authorization, table, client, hours),
                                    remembered=bool(remembered))

    def snowflake_credits(self, connection: str, days: int = 30, confirmed: bool = False) -> dict[str, Any]:
        """Credits used per warehouse per UTC day (ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY), as credits,
        never money. It runs on the connection's warehouse, so without ``confirmed`` nothing runs."""
        from .engines import snowflake_credits
        days = int(days)
        snowflake_credits.statement(days)   # refuses a number of days it doesn't offer
        return self._snowflake_read(connection, bool(confirmed), lambda conn, authorization, client:
                                    snowflake_credits.warehouse_credits(conn, authorization, days=days, client=client))

    def connection_check(self, connection: str) -> dict[str, Any]:
        """Settings > Connections' Check (PAR-003, Preview): one connection's check in the shared result
        (connection_check.py). ``connection`` is ``fabric`` for this PC's own Fabric sign-in, or a key
        from engine_profiles' connections (``profile:<id>:<connection>``). Reads only: no job starts, no
        warehouse resumes and no sign-in window opens."""
        from . import connection_check as cc
        if connection == "fabric":
            account = self._saved_account()  # type: ignore[attr-defined]
            user = account.get("username")
            fabric = self._quiet_fabric() if user else None  # type: ignore[attr-defined]
            if user and fabric is None:
                user = None  # the saved sign-in has expired: the check says to sign in again
            return cc.check_fabric(user, account.get("realm"),
                                   fabric.list_workspaces if fabric else list).as_dict()
        conn, _, _ = self._connection(connection)
        platform = conn.get("platform")
        if platform == "snowflake":
            return cc.check_snowflake(conn).as_dict()
        if platform == "databricks":
            from .engines import databricks_auth
            try:
                client = self._discovery_client(conn)
            except databricks_auth.DatabricksAuthError as exc:
                return cc.from_databricks({"host": str(conn.get("host") or ""), "signed_in": False, "parts": {},
                                           "error": str(exc)}).as_dict()
            return cc.check_databricks(conn, client).as_dict()
        raise ValueError("Only Fabric, Databricks and Snowflake connections can be checked.")

    def _runs_reader(self, connection: str) -> Any:
        from .engines import databricks_jobs
        conn, _, _ = self._connection(connection)
        return databricks_jobs.Runs(self._discovery_client(conn))

    def databricks_runs(self, connection: str, days: int = 1, mine: bool = True) -> dict[str, Any]:
        """Job runs and Lakeflow pipeline updates of the last ``days`` days, newest first, from the
        workspace of ``connection`` (a key from engine_connections). ``mine`` keeps the signed-in
        person's own. Every request is a GET: nothing starts and nothing bills DBUs."""
        from .engines import databricks_auth, databricks_discovery, databricks_sql
        try:
            reader = self._runs_reader(connection)
            who = ""
            if mine:
                me = databricks_discovery._object(reader.client.get("/api/2.0/preview/scim/v2/Me"), "the signed-in user")
                who = str(me.get("userName") or "")
            out = reader.list(days=int(days), mine=who)
        except databricks_auth.DatabricksAuthError as exc:
            return {"signed_in": False, "error": redact.secrets(str(exc)), "rows": []}
        except (databricks_sql.DatabricksError, databricks_discovery.OddReply) as exc:
            return {"signed_in": True, "error": "Couldn't read who you're signed in as: " + redact.secrets(str(exc)), "rows": []}
        return redact.walk(out | {"user": who})

    def databricks_run(self, connection: str, run_id: str) -> dict[str, Any]:
        """One job run with its tasks, the failed ones' errors and notebook paths, and its parameters."""
        return redact.walk(self._runs_reader(connection).run(str(run_id)))

    def _billing_root(self) -> Path:
        from .service import data_dir
        return Path(data_dir()) / "databricks-billing"

    def databricks_billing(self, connection: str, warehouse_id: str = "", days: int = 7,
                           confirmed: bool = False, job_ids: list[str] | None = None) -> dict[str, Any]:
        """DBUs billed in the last ``days`` days by job, pipeline, warehouse and cluster. Without
        ``confirmed`` nothing runs: the answer says which warehouse would run the query and its state
        (a GET). With it, the query runs on that warehouse under a confirmed authorization. With
        ``job_ids`` (jobs linked to a workload), the same session also reads those jobs' DBUs per run."""
        from .engines import databricks_auth, databricks_billing, databricks_discovery, databricks_sql
        conn, policy, profile = self._connection(connection)
        warehouse = warehouse_id or str((conn.get("compute") or {}).get("warehouse_id") or "")
        if not warehouse:
            raise ValueError("Pick a SQL warehouse to read billing with.")
        if not _COMPUTE_ID.fullmatch(warehouse):
            raise ValueError("That warehouse id isn't one Databricks gives (letters, digits, - . and _).")
        databricks_billing.query(int(days))   # refuses a number of days it doesn't offer
        jobs = databricks_billing.job_ids(job_ids)   # refuses anything but job ids, before anything runs
        # The profile's execution policy first, as for any remote cell: "never" refuses before anything,
        # "policy" with this engine allowed runs without asking, and otherwise the person confirms.
        try:
            standing = auth.from_policy(policy, profile, registry.DATABRICKS_SQL.id, warehouse)
        except auth.RemoteNotAuthorized as exc:
            return {"ok": False, "refused": True, "error": str(exc)}
        if standing is None and not confirmed:
            try:
                info = databricks_discovery.warehouse_row(self._discovery_client(conn).warehouse(warehouse))
            except (databricks_auth.DatabricksAuthError, databricks_sql.DatabricksError, databricks_discovery.OddReply) as exc:
                return {"needs_confirm": True, "warehouse": {"id": warehouse}, "error": redact.secrets(str(exc))}
            return {"needs_confirm": True, "warehouse": info}
        signer = getattr(self, "_auth", None)
        who = ""
        if signer is not None and hasattr(signer, "signed_in_user"):
            who = signer.signed_in_user() or ""
        authorization = standing or auth.confirmed(registry.DATABRICKS_SQL.id, warehouse, who or "this PC's user")
        try:
            result = databricks_billing.read(self._engine_adapter(registry.DATABRICKS_SQL.id), conn, warehouse,
                                             int(days), authorization, jobs or None)
        except databricks_auth.DatabricksAuthError as exc:
            return {"ok": False, "error": redact.secrets(str(exc))}
        if result.get("ok"):
            databricks_billing.save(self._billing_root(), str(conn.get("host") or ""), result)
        return redact.walk(result)

    def _snowflake_credits_root(self) -> Path:
        from .service import data_dir
        return Path(data_dir()) / "snowflake-credits"

    def snowflake_query_credits(self, connection: str, warehouse: str = "", days: int = 30,
                                tags: list[str] | None = None, confirmed: bool = False) -> dict[str, Any]:
        """Credits of the queries carrying ``tags`` in the last ``days`` days, worked out from
        QUERY_HISTORY (engines/snowflake_query_credits.py). The read runs one SELECT on ``warehouse``,
        which resumes it if it is suspended, so without ``confirmed`` nothing runs: the answer names
        the warehouse. The profile's execution policy answers first, as for Databricks billing."""
        from .engines import snowflake_query_credits as sqc
        from .engines.snowflake_auth import SnowflakeAuthError
        from .engines.snowflake_warehouse import target_for
        conn, policy, profile = self._connection(connection)
        if conn.get("platform") != "snowflake":
            raise ValueError("That connection isn't a Snowflake connection.")
        name = warehouse or str(conn.get("warehouse") or "")
        if not name:
            raise ValueError("Pick a Snowflake warehouse to read query history with.")
        if not re.fullmatch(r"[A-Za-z0-9_$]{1,255}", name):
            raise ValueError("That warehouse name isn't one KratosForge can use (letters, digits, _ and $).")
        sqc.query(int(days), tags)   # refuses days it doesn't offer and tags that aren't plain text
        target = target_for(conn, name)
        try:
            standing = auth.from_policy(policy, profile, registry.SNOWFLAKE_SQL.id, target)
        except auth.RemoteNotAuthorized as exc:
            return {"ok": False, "refused": True, "error": str(exc)}
        if standing is None and not confirmed:
            return {"needs_confirm": True, "warehouse": {"name": name, "account": conn.get("account") or ""}}
        signer = getattr(self, "_auth", None)
        who = signer.signed_in_user() or "" if signer is not None and hasattr(signer, "signed_in_user") else ""
        authorization = standing or auth.confirmed(registry.SNOWFLAKE_SQL.id, target, who or "this PC's user")
        try:
            result = sqc.read(self._engine_adapter(registry.SNOWFLAKE_SQL.id), conn, name, int(days), tags,
                              authorization)
        except SnowflakeAuthError as exc:
            return {"ok": False, "error": redact.secrets(str(exc))}
        if result.get("ok"):
            sqc.save(self._snowflake_credits_root(), str(conn.get("account") or ""), result)
        return redact.walk(result)

    def databricks_billing_last(self, connection: str) -> dict[str, Any]:
        """The last billing read for this connection's workspace, kept on this PC; empty when none."""
        from .engines import databricks_billing
        conn, _, _ = self._connection(connection)
        return databricks_billing.last(self._billing_root(), str(conn.get("host") or "")) or {}

    def _sync_pairs(self) -> Any:
        from .engines import databricks_workspace_sync as wsync
        from .service import data_dir
        return wsync.Pairs(Path(data_dir()) / "databricks-sync" / "pairs.json")

    def _sync_client(self, pair: dict[str, Any]) -> Any:
        conn, _, _ = self._connection(str(pair.get("connection") or ""))
        return self._discovery_client(conn)

    def databricks_sync_pairs(self) -> dict[str, Any]:
        """The synced folder pairs on this PC (no files read)."""
        pairs = self._sync_pairs().all()["pairs"]
        return {"pairs": [{"id": pid, "name": p.get("name", ""), "connection": p.get("connection", ""), "local": p.get("local", ""),
                           "remote": p.get("remote", ""), "synced": len(p.get("files") or {})} for pid, p in sorted(pairs.items())]}

    def databricks_sync_pair_save(self, name: str, connection: str, local: str, remote: str) -> dict[str, Any]:
        """Pair a folder on this PC with a workspace folder. Nothing is read or written in Databricks."""
        from .engines import databricks_workspace_sync as wsync
        self._connection(connection)   # a connection this PC has
        pair = wsync.new_pair(name, connection, local, remote)
        store = self._sync_pairs()
        if any(p.get("local") == pair["local"] and p.get("remote") == pair["remote"] for p in store.all()["pairs"].values()):
            raise ValueError("Those two folders are already paired.")
        pair_id = "s-" + uuid.uuid4().hex[:10]
        store.put(pair_id, pair)
        return {"id": pair_id}

    def databricks_sync_pair_remove(self, pair: str) -> dict[str, Any]:
        """Forget a pair. No file is touched on this PC or in Databricks."""
        self._sync_pairs().get(pair)
        self._sync_pairs().remove(pair)
        return {"removed": pair}

    def databricks_sync_compare(self, pair: str) -> dict[str, Any]:
        """What pushing would do, file by file. GETs only."""
        from .engines import databricks_workspace_sync as wsync
        p = self._sync_pairs().get(pair)
        return redact.walk(wsync.compare(self._sync_client(p), p))

    def databricks_sync_push(self, pair: str, files: list[str], deletes: list[str] | None = None,
                             confirm_deletes: bool = False) -> dict[str, Any]:
        """Write ``files`` to the workspace folder as you; delete ``deletes`` there only with
        ``confirm_deletes``. Compares again first, so a file changed in Databricks is never overwritten."""
        from .engines import databricks_workspace_sync as wsync
        store = self._sync_pairs()
        p = store.get(pair)
        out = wsync.push(self._sync_client(p), p, [str(f) for f in files or []], [str(d) for d in deletes or []],
                         bool(confirm_deletes))
        store.put(pair, p | {"files": out.pop("files")})
        return redact.walk(out)

    def databricks_sync_pull(self, pair: str, files: list[str]) -> dict[str, Any]:
        """Bring workspace changes to this PC for files unchanged here since the last sync."""
        from .engines import databricks_workspace_sync as wsync
        store = self._sync_pairs()
        p = store.get(pair)
        out = wsync.pull(self._sync_client(p), p, [str(f) for f in files or []])
        store.put(pair, p | {"files": out.pop("files")})
        return redact.walk(out)

    # ---- Source control > Bundles (Preview)

    def _bundle_profile(self, connection: str) -> str:
        """The Databricks CLI profile a connection signs in with: bundles run the CLI as that profile."""
        conn, _, _ = self._connection(connection)
        cred = conn.get("credential") or {}
        if conn.get("platform") != "databricks" or cred.get("method") != "cli-profile" or not cred.get("profile"):
            raise ValueError("Bundles run with the Databricks CLI: pick a connection that signs in with a CLI profile.")
        return str(cred["profile"])

    def _bundle_runner(self) -> Any:
        import subprocess
        return getattr(self, "_bundle_run", None) or subprocess.run

    def databricks_bundle_targets(self, folder: str) -> dict[str, Any]:
        """The bundle's name and targets from databricks.yml in ``folder``. Reads that file only."""
        from .engines import databricks_bundles
        return databricks_bundles.targets(folder)

    # A bundle that runs commands on this PC (scripts hooks, artifact builds, Python code) answers
    # needs_confirm with the commands and their digest; ``allow_commands`` is that digest once seen.

    def databricks_bundle_validate(self, folder: str, target: str, connection: str,
                                   allow_commands: str = "") -> dict[str, Any]:
        """``databricks bundle validate``: problems in the files. Changes nothing in Databricks."""
        from .engines import databricks_bundles
        return databricks_bundles.validate(folder, target, self._bundle_profile(connection), self._bundle_runner(),
                                           str(allow_commands or ""))

    def databricks_bundle_plan(self, folder: str, target: str, connection: str,
                               allow_commands: str = "") -> dict[str, Any]:
        """What deploying ``target`` would create, update, delete or rebuild. Changes nothing in Databricks."""
        from .engines import databricks_bundles
        return databricks_bundles.plan(folder, target, self._bundle_profile(connection), self._bundle_runner(),
                                       str(allow_commands or ""))

    def databricks_bundle_deploy(self, folder: str, target: str, connection: str, digest: str,
                                 typed: str = "", allow_commands: str = "") -> dict[str, Any]:
        """Deploy ``target`` as the connection's CLI profile, if the plan is still the one with
        ``digest``. A plan that deletes or rebuilds, or a production target, needs ``typed`` == target.
        Deploying runs no job or pipeline."""
        from .engines import databricks_bundles
        return databricks_bundles.deploy(folder, target, self._bundle_profile(connection), str(digest or ""),
                                         str(typed or ""), self._bundle_runner(), str(allow_commands or ""))

    def engine_connection_save(self, profile: str = "", profile_name: str = "", databricks_cli: str = "",
                               snowflake_cli: str = "", warehouse_id: str = "", cluster_id: str = "",
                               catalog: str = "", schema: str = "", label: str = "", replace: str = "") -> dict[str, Any]:
        """Add a connection to ``profile`` (or a new profile called ``profile_name``) that signs in
        with a Databricks CLI profile or a Snowflake CLI connection, named here and read from the
        CLI's own file: its host or account comes from there, never from the app. ``replace`` names
        a connection of the profile to change instead. The profile is validated, so no value that
        looks like a secret is ever written."""
        if bool(databricks_cli) == bool(snowflake_cli):
            raise ValueError("Pick one Databricks CLI profile or one Snowflake CLI connection.")
        for what, value in (("warehouse", warehouse_id), ("cluster", cluster_id)):
            if value and not _COMPUTE_ID.fullmatch(value):
                raise ValueError(f"That {what} id isn't one Databricks gives (letters, digits, - . and _).")
        for what, value in (("catalog", catalog), ("schema", schema), ("label", label)):
            if value and not _NAME_TEXT.fullmatch(value):
                raise ValueError(f"The {what} must be one line of up to 255 characters.")
        if databricks_cli:
            entry = next((p for p in connprofiles.databricks_cli_profiles().get("profiles") or []
                          if p.get("name") == databricks_cli), None)
            if entry is None or not entry.get("host"):
                raise ValueError(f"There's no Databricks CLI profile {databricks_cli!r} with a workspace on this PC.")
            conn = connprofiles.connection_from_cli_profile(entry)
            conn["compute"] = {"warehouse_id": warehouse_id, "cluster_id": cluster_id, "serverless": False}
            conn |= {"catalog": catalog, "schema": schema}
        else:
            entry = next((c for c in connprofiles.snowflake_cli_connections().get("connections") or []
                          if c.get("name") == snowflake_cli), None)
            if entry is None:
                raise ValueError(f"There's no Snowflake CLI connection {snowflake_cli!r} on this PC.")
            conn = connprofiles.connection_from_cli_connection(entry)
        conn["label"] = label
        store = self._profiles()
        if profile:
            data = store.load(profile)
        else:
            if not profile_name.strip():
                raise ValueError("Name the new profile.")
            existing = {str(p.get("id")) for p in store.list()}
            data = {"id": _new_id(existing), "name": profile_name.strip(), "kind": "local", "connections": []}
        if replace and not any(c.get("id") == replace for c in data.get("connections") or []):
            raise ValueError(f"The profile has no connection {replace!r} to change.")
        conns = [c for c in data.get("connections") or [] if c.get("id") != replace] if replace else \
            list(data.get("connections") or [])
        taken = {str(c.get("id")) for c in conns}
        base, n = conn["id"], 2
        while conn["id"] in taken:
            conn["id"] = f"{base[:36]}-{n}"
            n += 1
        conns.append(conn)
        data["connections"] = conns
        data["kind"] = _kind_for(conns)
        if data.get("validation"):
            data["validation"] = {"status": "not_checked", "checked_at": None, "problems": []}
        saved = store.save(data)
        return {"profile": saved["id"], "connection": conn["id"], "key": f"profile:{saved['id']}:{conn['id']}"}

    def engine_connection_remove(self, profile: str, connection: str) -> dict[str, Any]:
        """Take one connection out of a profile. The CLI's own profile or connection stays as it is."""
        store = self._profiles()
        data = store.load(profile)
        conns = [c for c in data.get("connections") or [] if c.get("id") != connection]
        if len(conns) == len(data.get("connections") or []):
            raise ValueError(f"The profile has no connection {connection!r}.")
        data["connections"] = conns
        data["kind"] = _kind_for(conns)
        for key in ("defaults",):
            if (data.get(key) or {}).get("connection") == connection:
                data[key]["connection"] = ""
        for section in ("environments", "deploy"):
            for mapping in (data.get(section) or {}).values():
                if isinstance(mapping, dict):
                    mapping.pop(connection, None)
        store.save(data)
        return {"profile": profile, "removed": connection}

    # ---- before choosing

    def _engine_target(self, engine: str, connection: str, workspace_id: str, lakehouse_id: str,
                       lakehouse_name: str) -> dict[str, Any]:
        """Where the engine runs, and the options its session opens with."""
        if engine == registry.FABRIC_SPARK.id:
            if not (workspace_id and lakehouse_id):
                raise ValueError("Attach a lakehouse to this notebook first: Fabric Spark runs on its workspace.")
            return {"target": f"{workspace_id}/{lakehouse_id}", "name": lakehouse_name or lakehouse_id,
                    "options": {"workspace_id": workspace_id, "lakehouse_id": lakehouse_id}, "policy": {},
                    "profile": "", "host": ""}
        conn, policy, profile = self._connection(connection) if connection else ({}, {}, "")
        if not conn:
            raise ValueError("Pick a Databricks connection first.")
        compute = conn.get("compute") or {}
        key = "warehouse_id" if engine == registry.DATABRICKS_SQL.id else "cluster_id"
        target = str(compute.get(key) or "")
        if not target:
            what = "SQL warehouse" if key == "warehouse_id" else "cluster"
            raise ValueError(f"The connection names no {what}. Add its ID to the connection (or the CLI profile's "
                             f"{key}).")
        return {"target": target, "name": target, "options": {"connection": conn, key: target},
                "policy": policy, "profile": profile, "host": conn.get("host", "")}

    def _engine_read_target(self, engine: str, t: dict[str, Any]) -> dict[str, Any]:
        """The warehouse's or cluster's name and state. Reading never starts it."""
        from .engines.databricks_auth import provider_for
        from .engines.databricks_sql import Client
        client = Client(provider_for(t["options"]["connection"]))
        if engine == registry.DATABRICKS_SQL.id:
            w = client.warehouse(t["target"])
            return {"name": w.get("name") or t["target"], "state": w.get("state", ""),
                    "auto_stop": w.get("auto_stop_mins")}
        c = client.cluster(t["target"])
        return {"name": c.get("cluster_name") or t["target"], "state": c.get("state", ""),
                "auto_stop": c.get("autotermination_minutes")}

    def engine_prepare(self, notebook: str, engine: str, connection: str = "", workspace_id: str = "",
                       lakehouse_id: str = "", lakehouse_name: str = "", cells: list[str] | None = None) -> dict[str, Any]:
        """What choosing ``engine`` for ``notebook`` would do. Starts nothing and changes nothing."""
        desc = registry.get(engine)
        _pickable(desc)
        mgr = self._engine_manager()
        current = mgr.engine_of(notebook) or KERNEL
        transition = {"needed": False, "loses": [], "decisions": [], "message": ""}
        if current != engine and current != KERNEL:
            transition = mgr.transition(notebook, engine) if engine != KERNEL else {
                "needed": True, "loses": [f"variables and tables in the {registry.get(current).label} session"],
                "decisions": ["close"], "message": ""}
        elif current == KERNEL and engine != KERNEL:
            transition = {"needed": True, "decisions": ["close", "keep"], "message": "",
                          "loses": [("nothing: the Python session on this PC stays open, and comes back when you "
                                    "switch back")]}
        out: dict[str, Any] = {"engine": desc.as_dict() | {"bills": BILLS.get(desc.billing, "")}, "from": current,
                               "transition": transition, "confirm": False, "target": None, "cells": []}
        for i, source in enumerate(cells or []):
            req = cell_request(source)
            verdict = check_cell(desc, req.language, req.dialect)
            if not verdict["ok"] or verdict["level"] in ("simulated", "translated"):
                out["cells"].append({"index": i, "language": req.language, **verdict})
        if not desc.remote:
            return out
        t = self._engine_target(engine, connection, workspace_id, lakehouse_id, lakehouse_name)
        policy = t["policy"]
        mode = policy.get("remote_compute", "ask")
        out["policy"] = {"mode": mode, "profile": t["profile"]}
        out["confirm"] = mode != "policy" or engine not in (policy.get("allowed_remote_engines") or [])
        out["target"] = {"id": t["target"], "name": t["name"], "host": t["host"], "state": ""}
        out["grant_minutes"] = auth.CONFIRM_MINUTES
        out["risk"] = self._engine_risk(engine, desc, t, out, cells or [])
        return out

    def _engine_risk(self, engine: str, desc: Any, t: dict[str, Any], out: dict[str, Any],
                     cells: list[str]) -> dict[str, Any]:
        """Advice only: never blocks. A part that can't be read says "couldn't run"."""
        lines: list[dict[str, str]] = []
        if out["policy"]["mode"] == "never":
            lines.append({"outcome": "warning", "text": f"The profile {t['profile']!r} doesn't allow remote compute, "
                                                        "so the session will be refused."})
        if engine == registry.FABRIC_SPARK.id:
            from . import app_settings
            if not app_settings.value("allow_fabric_runs"):
                lines.append({"outcome": "warning", "text": "Your organization's policy doesn't allow runs in "
                                                            "Fabric from KratosForge, so the session will be refused. "
                                                            + app_settings.ask_it("allow_fabric_runs")})
            lines.append({"outcome": "info", "text": "A Spark session uses Fabric capacity from its start until it "
                                                     "closes or times out."})
        else:
            try:
                state = self._engine_read_target(engine, t)
                out["target"].update(name=state["name"], state=state["state"])
                what = "warehouse" if engine == registry.DATABRICKS_SQL.id else "cluster"
                if state["state"] not in ("RUNNING", "STARTING", "PENDING", "RESIZING"):
                    lines.append({"outcome": "info", "text": f"The {what} is {state['state'].lower() or 'stopped'}, so "
                                                             "it will start and bill DBUs."})
                if not state["auto_stop"]:
                    lines.append({"outcome": "warning", "text": f"The {what} has auto-stop turned off, so it keeps "
                                                                "billing DBUs until someone stops it."})
                else:
                    lines.append({"outcome": "info", "text": f"It stops by itself after {state['auto_stop']} idle "
                                                             "minutes."})
            except Exception as exc:  # noqa: BLE001 - advice that can't be read says so
                # Only the HTTP status or the error's kind: an error's text can quote a request.
                status = re.search(r"HTTP \d{3}", str(exc))
                lines.append({"outcome": "unknown", "text": "Couldn't run: couldn't read the "
                              f"{'warehouse' if engine == registry.DATABRICKS_SQL.id else 'cluster'} "
                              f"({status.group(0) if status else type(exc).__name__})."})
        writes = [i for i, s in enumerate(cells) if _WRITES.search(_MAGIC.sub("", s.lstrip(), count=1))]
        if writes:
            lines.append({"outcome": "warning", "text": f"{len(writes)} cell{'s' if len(writes) != 1 else ''} may "
                                                        f"change data on {out['target']['name']} (cell "
                                                        f"{', '.join(str(i + 1) for i in writes[:5])})."})
        else:
            lines.append({"outcome": "info", "text": "No cell looks like it writes data."})
        if out["cells"]:
            lines.append({"outcome": "warning", "text": f"{len(out['cells'])} cell"
                          f"{'s' if len(out['cells']) != 1 else ''} can't run on {desc.label} or run translated."})
        outcomes = {x["outcome"] for x in lines}
        result = "warning" if "warning" in outcomes else ("unknown" if "unknown" in outcomes else "pass")
        return {"outcome": result, "lines": lines}

    # ---- choosing

    def engine_select(self, notebook: str, engine: str, decision: str | None = None, confirmed: bool = False,
                      connection: str = "", workspace_id: str = "", lakehouse_id: str = "",
                      lakehouse_name: str = "") -> dict[str, Any]:
        """Make ``engine`` the notebook's engine. Its session opens in the background: poll engine_state."""
        mgr = self._engine_manager()
        if engine == KERNEL:
            current = mgr.engine_of(notebook)
            if current is not None and decision != "close":
                raise SwitchNeeded({"message": "Switching back closes the session.", "decisions": ["close"]})
            mgr.close(notebook)
            self._engine_choice.pop(notebook, None)
            self._engine_jobs.pop(notebook, None)
            return _with_notes({"engine": KERNEL, "status": "ready"}, mgr.notes(notebook))
        desc = registry.get(engine)
        _pickable(desc)
        authorization = None
        config_options: dict[str, Any] = {}
        target = ""
        choice: dict[str, Any] = {"engine": engine, "label": desc.label, "remote": desc.remote,
                                  "bills": BILLS.get(desc.billing, ""), "target": None}
        if desc.remote:
            t = self._engine_target(engine, connection, workspace_id, lakehouse_id, lakehouse_name)
            target, config_options = t["target"], t["options"]
            authorization = auth.from_policy(t["policy"], t["profile"], engine, target) if t["policy"] else None
            if authorization is None:
                if not confirmed:
                    raise PermissionError(f"{desc.label} runs on remote compute that may be billed. Confirm it first.")
                who = ""
                signer = getattr(self, "_auth", None)
                if signer is not None:
                    who = signer.signed_in_user() or ""
                authorization = auth.confirmed(engine, target, who or "this PC's user")
            choice["target"] = {"id": target, "name": t["name"], "host": t["host"]}
            choice["expires_at"] = authorization.as_dict()["expires_at"]
            choice["reason"] = authorization.reason
        current = mgr.engine_of(notebook)
        if current is not None and current != engine:
            t = mgr.transition(notebook, engine)
            if t["needed"] and decision not in t["decisions"]:
                raise SwitchNeeded(t)
        job = _Job("starting")
        self._engine_jobs[notebook] = job
        self._engine_choice[notebook] = choice | {"status": "starting"}

        def start() -> None:
            try:
                mgr.switch(notebook, engine, decision if current not in (None, engine) else None,
                           SessionConfig(notebook, options=config_options), target, authorization)
                job.notes = mgr.notes(notebook)
                job.status = "ready"
            except Exception as exc:  # noqa: BLE001 - the person reads it from engine_state
                job.status, job.error = "error", redact.secrets(str(exc))
            finally:
                job.done.set()

        threading.Thread(target=start, daemon=True, name=f"engine-start-{notebook}").start()
        return {"engine": engine, "status": "starting"}

    def engine_state(self, notebook: str) -> dict[str, Any]:
        """The notebook's engine and whether its session is starting, ready or failed."""
        self._engine_manager()
        choice = self._engine_choice.get(notebook)
        if not choice:
            return {"engine": KERNEL, "status": "ready"}
        job = self._engine_jobs.get(notebook)
        status = job.status if job else "ready"
        out = dict(choice) | {"status": status}
        if job and job.error:
            out["error"] = job.error
        notes: list[str] = []
        if job and job.notes:
            notes, job.notes = job.notes, []    # said once, not on every poll
        return _with_notes(out, notes)

    # ---- running cells

    def engine_start_cell(self, notebook: str, source: str) -> dict[str, Any]:
        """Run one cell on the notebook's engine, in the background: poll engine_poll_cell."""
        mgr = self._engine_manager()
        state = self.engine_state(notebook)
        if state["engine"] == KERNEL:
            raise ValueError("This notebook runs on Python (this PC); its cells run in the kernel.")
        if state["status"] != "ready":
            raise ValueError(state.get("error") or f"{state['label']} is still starting.")
        running = self._engine_cells.get(notebook)
        if running and running.status == "running":
            raise RuntimeError("A cell is already running on this engine. Wait for it, or Cancel it.")
        req = cell_request(source)
        verdict = mgr.check(notebook, req)
        if not verdict["ok"]:
            return {"status": "unsupported", "reason": verdict["reason"], "engine": state["engine"]}
        job = _Job()
        self._engine_cells[notebook] = job

        def run() -> None:
            try:
                job.result = mgr.execute(notebook, req).as_dict()
                job.status = job.result["status"]
            except Exception as exc:  # noqa: BLE001 - the cell shows it as its error
                job.status = "error"
                job.result = {"status": "error", "outputs": [{"type": "error", "ename": type(exc).__name__,
                                                              "evalue": redact.secrets(str(exc))}],
                              "seconds": time.monotonic() - job.started, "rows": None, "engine": state["engine"]}
            finally:
                job.done.set()

        threading.Thread(target=run, daemon=True, name=f"engine-cell-{notebook}").start()
        return {"status": "running", "engine": state["engine"]}

    def engine_poll_cell(self, notebook: str, wait: float = 0.4) -> dict[str, Any]:
        self._engine_manager()
        job = self._engine_cells.get(notebook)
        if job is None:
            return {"status": "idle"}
        job.done.wait(timeout=max(0.0, min(float(wait), 5.0)))
        if job.status == "running":
            return {"status": "running", "seconds": round(time.monotonic() - job.started, 1)}
        return dict(job.result)

    def engine_cancel(self, notebook: str) -> dict[str, Any]:
        return {"cancelled": self._engine_manager().cancel(notebook)}

    def engine_close(self, notebook: str) -> dict[str, Any]:
        """Close the notebook's engine sessions (kept ones too); it goes back to Python (this PC)."""
        mgr = self._engine_manager()
        mgr.close(notebook)
        self._engine_choice.pop(notebook, None)
        self._engine_jobs.pop(notebook, None)
        return _with_notes({"engine": KERNEL, "status": "ready"}, mgr.notes(notebook))
