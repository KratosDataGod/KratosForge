"""The SQL page on a platform warehouse (WR-1091, Preview), mixed into ``Service``.

The SQL page's "Runs on" picker can point a tab at a Databricks SQL warehouse or a Snowflake warehouse
from Settings > Connections, besides a Fabric lakehouse or warehouse. KratosForge sends only queries that
read there: a Databricks session is opened read-only (engines/databricks_read_only.py) and the Snowflake
SQL engine only reads (engines/snowflake_warehouse.py). Each statement is checked before anything is
sent. What the sign-in may do on the warehouse is still up to the platform.

- ``platform_sql_start`` queues a run of the tab's SQL. A run can start a stopped Databricks warehouse
  (DBUs) or resume a suspended Snowflake one (credits), so the profile's execution policy answers
  first ("never" refuses, "policy" with the engine allowed runs), and otherwise, without ``confirmed``,
  nothing runs: the answer is ``needs_confirm`` with where it would run and the warehouse's state,
  read without starting it, and ``remember`` (the sql_platform_remember policy) says whether the
  confirm may offer "Don't ask again"; with that policy off, a remembered yes isn't taken. With it, the run goes to the SQL page's own runs (sql_exec.start_platform),
  so ``sql_status``, ``sql_page``, ``sql_cancel`` and ``sql_export`` follow it like any other run.
- ``platform_sql_preview`` is a catalog page's Preview rows: ``SELECT * FROM <the table> LIMIT 100``,
  written here with the name quoted for the platform, then run as ``platform_sql_start`` runs a query.
- ``platform_sql_select`` writes that SELECT, quoted for the platform, without running anything: for
  Open in SQL editor and Copy a SELECT.

Nothing here keeps the SQL or the rows past the run's own snapshot (sql_exec.py), and the audit line
names the connection, warehouse, account and role, never the SQL or a token.
"""

from __future__ import annotations

import re
import sys
import threading
import time
from typing import Any

from . import app_settings, redact
from .engines import authorization as auth
from .engines import registry

METHODS = {"platform_sql_start", "platform_sql_preview", "platform_sql_select"}

PLATFORM_ROWS = 10_000   # rows a platform run keeps on this PC; more is an error that says to narrow the query
PREVIEW_ROWS = 100
_PART = re.compile(r"^[^\x00-\x1f\x7f]{1,255}$")


def select_sql(platform: str, parts: list[str], limit: int = PREVIEW_ROWS) -> str:
    """``SELECT * FROM <parts> LIMIT <limit>``, each part quoted as the platform quotes names, so a name
    is always read as a name (backticks on Databricks, double quotes on Snowflake)."""
    from sqlglot import exp
    if platform not in ("databricks", "snowflake"):
        raise ValueError("Pick a Databricks or Snowflake connection.")
    if not isinstance(parts, list) or not 1 <= len(parts) <= 3 or not all(isinstance(p, str) and _PART.fullmatch(p) for p in parts):
        raise ValueError("Name a table as catalog, schema and table (or database, schema and table).")
    names = [exp.to_identifier(p, quoted=True) for p in parts]
    table = exp.Table(this=names[-1], db=names[-2] if len(names) > 1 else None,
                      catalog=names[-3] if len(names) > 2 else None)
    return exp.select("*").from_(table).limit(int(limit)).sql(dialect=platform)


def _dialect(conn: dict[str, Any]) -> str:
    platform = str(conn.get("platform") or "")
    if platform not in ("databricks", "snowflake"):
        raise ValueError("The SQL page runs on Databricks SQL warehouses and Snowflake warehouses from Settings > "
                         "Connections. Pick one of those.")
    return platform


class PlatformSqlMixin:
    """Uses EnginesMixin's _connection, _discovery_client, _snowflake_warehouse and _engine_adapter, and
    Service's sql_runs."""

    def _platform_target(self, connection: str) -> tuple[dict[str, Any], dict[str, Any], str, str, Any, str]:
        """(connection, policy, profile, platform, engine descriptor, authorization target)."""
        from .engines.snowflake_warehouse import target_for
        conn, policy, profile = self._connection(connection)  # type: ignore[attr-defined]
        platform = _dialect(conn)
        if platform == "databricks":
            warehouse = str((conn.get("compute") or {}).get("warehouse_id") or "")
            if not warehouse:
                raise ValueError("This Databricks connection has no SQL warehouse. Pick one for it in Settings > Connections.")
            return conn, policy, profile, platform, registry.DATABRICKS_SQL, warehouse
        warehouse = str(conn.get("warehouse") or "")
        if not warehouse:
            raise ValueError("This Snowflake connection has no warehouse. Pick one for it in Settings > Connections.")
        return conn, policy, profile, platform, registry.SNOWFLAKE_SQL, target_for(conn, warehouse)

    def _platform_about(self, conn: dict[str, Any], platform: str) -> dict[str, Any]:
        """Where a run goes, as the confirm names it: never a token."""
        if platform == "databricks":
            return {"platform": platform, "host": str(conn.get("host") or ""), "role": "",
                    "warehouse": {"id": str((conn.get("compute") or {}).get("warehouse_id") or "")}}
        return {"platform": platform, "account": str(conn.get("account") or ""), "role": str(conn.get("role") or ""),
                "warehouse": {"name": str(conn.get("warehouse") or "")}}

    def _platform_warehouse(self, conn: dict[str, Any], platform: str) -> dict[str, Any]:
        """The warehouse's name, state, size and auto-stop, read without starting or resuming it."""
        if platform == "snowflake":
            return self._snowflake_warehouse(conn, str(conn.get("warehouse") or ""))  # type: ignore[attr-defined]
        from .engines import databricks_auth, databricks_discovery, databricks_sql
        warehouse = str((conn.get("compute") or {}).get("warehouse_id") or "")
        try:
            row = databricks_discovery.warehouse_row(self._discovery_client(conn).warehouse(warehouse))  # type: ignore[attr-defined]
        except (databricks_auth.DatabricksAuthError, databricks_sql.DatabricksError, databricks_discovery.OddReply) as exc:
            return {"id": warehouse, "error": redact.secrets(str(exc))}
        return row | {"state": str(row.get("state") or "").lower()}

    def _platform_run(self, connection: str, query: str, confirmed: bool, remembered: bool) -> dict[str, Any]:
        conn, policy, profile, platform, engine, target = self._platform_target(connection)
        about = self._platform_about(conn, platform)
        try:
            standing = auth.from_policy(policy, profile, engine.id, target)
        except auth.RemoteNotAuthorized as exc:
            return about | {"ok": False, "refused": True, "error": str(exc)}
        # The sql_platform_remember policy (false) takes away "Don't ask again": a remembered yes is then
        # no yes, and the confirm comes back without its checkbox.
        remember = bool(app_settings.value("sql_platform_remember"))
        if standing is None and (not confirmed or (remembered and not remember)):
            return redact.walk(about | {"needs_confirm": True, "remember": remember,
                                        "warehouse": self._platform_warehouse(conn, platform)})
        signer = getattr(self, "_auth", None)
        who = (signer.signed_in_user() or "") if signer is not None and hasattr(signer, "signed_in_user") else ""
        by = (who or "this PC's user") + (" (remembered choice)" if remembered else "")
        authorization = standing or auth.confirmed(engine.id, target, by)
        adapter = self._engine_adapter(engine.id)  # type: ignore[attr-defined]

        def runner(run: Any) -> Any:
            from .engines.contract import CellRequest, SessionConfig
            options: dict[str, Any] = {"connection": conn, "read_only": True}
            session = adapter.open_session(SessionConfig("sql-page", options=options), authorization)
            run.session = session
            try:
                # A Stop (or the time limit) that came while the session opened: send nothing.
                if run.stop_reason:
                    return None
                # One that lands between that check and execute reaches a session with no cell running yet,
                # which ignores it; the watcher sends it again until the session takes it, so the statement
                # is cancelled on the warehouse and doesn't run on to the end.
                done = threading.Event()
                watcher = threading.Thread(target=_cancel_when_stopped, args=(run, session, done), daemon=True,
                                           name=f"sql-stop-{run.id}")
                watcher.start()
                try:
                    result = session.execute(CellRequest(run.query, language="sql", dialect=platform,
                                                         result_rows=PLATFORM_ROWS))
                finally:
                    done.set()
                    watcher.join(1.0)
            finally:
                run.session = None
                session.close()
            run.platform["statement"] = str(getattr(session, "last_statement", "") or "")  # for the Profile tab
            if result.status == "cancelled":
                return None
            if result.status != "ok":
                error: dict[str, Any] = next((o for o in result.outputs if o.get("type") == "error"), {})
                raise RuntimeError(str(error.get("evalue") or "The warehouse didn't run the query."))
            return result.table

        warehouse = about["warehouse"].get("name") or about["warehouse"].get("id") or ""
        label = str(conn.get("label") or conn.get("id") or "")
        status = self.sql_runs.start_platform(  # type: ignore[attr-defined]
            query, platform, {"engine": engine.id, "platform": platform, "connection": label, "key": connection,
                              "warehouse": warehouse,
                              "account": about.get("account") or about.get("host") or "", "role": about.get("role") or ""},
            runner)
        return redact.walk(about | {"ok": True, "run": status,
                                    "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})

    def platform_sql_start(self, connection: str, query: str, confirmed: bool = False,
                           remembered: bool = False) -> dict[str, Any]:
        """Run the SQL page's query on the connection's warehouse, reading only. Without ``confirmed``
        (or a policy that allows the engine) nothing runs: ``needs_confirm`` says where and in what state.
        ``remembered`` marks a confirm from "Don't ask again" in the audit line."""
        if not isinstance(query, str) or not query.strip():
            raise ValueError("The query is empty.")
        return self._platform_run(str(connection), query, bool(confirmed), bool(remembered))

    def platform_sql_preview(self, connection: str, parts: list[str], confirmed: bool = False,
                             remembered: bool = False) -> dict[str, Any]:
        """A catalog page's Preview rows: the first 100 rows of the table ``parts`` names, read on the
        connection's warehouse, asking first as platform_sql_start does."""
        conn, _, _ = self._connection(str(connection))  # type: ignore[attr-defined]
        return self._platform_run(str(connection), select_sql(_dialect(conn), parts), bool(confirmed), bool(remembered))

    def platform_sql_profile(self, run_id: str, confirmed: bool = False) -> dict[str, Any]:
        """The Profile tab (PB-152, Preview) of a finished run on a Databricks or Snowflake warehouse: its
        steps and totals, read from the warehouse by the run's statement id only now, when the tab opens.
        Snowflake reads it with one more SELECT on the same warehouse (credits, as the run used); Databricks
        from query history, a GET request that uses no compute. Covered by the run's own go-ahead for that
        warehouse: a run that was never confirmed (or allowed by policy) has no profile to read.

        On Snowflake that SELECT can resume a suspended warehouse, so unless the profile's policy allows the
        engine it runs only with ``confirmed`` (the person clicked Read profile, which names the warehouse and
        the credits); without it the answer is ``needs_confirm`` and nothing is sent."""
        from .engines import platform_profile
        run = self.sql_runs._get(str(run_id))  # type: ignore[attr-defined]
        if run.target != "platform":
            raise ValueError("Only a run on a Databricks or Snowflake warehouse has a profile here.")
        if run.state != "completed":
            raise ValueError("Only a run that finished has a profile. Run the query again.")
        statement = platform_profile.checked_id(run.platform.get("statement"))
        connection = str(run.platform.get("key") or "")
        conn, policy, profile, platform, engine, target = self._platform_target(connection)
        if platform != run.platform.get("platform"):
            raise ValueError("This connection changed since the run. Run the query again to see its profile.")
        seconds = round(run.ended - run.started, 3) if run.ended and run.started else None
        out: dict[str, Any] = {"run": run.id, "platform": platform}
        try:
            # The profile's policy still applies: one that now forbids remote compute reads nothing.
            standing = auth.from_policy(policy, profile, engine.id, target)
            if platform == "snowflake":
                if not standing and not confirmed:
                    return redact.walk(out | {"ok": False, "needs_confirm": True,
                                              "warehouse": str(run.platform.get("warehouse") or "")})
                authorization = standing or auth.confirmed(engine.id, target, "Read profile on this run")
                result = platform_profile.snowflake_profile(conn, authorization, statement,
                                                            self._snowflake_client(conn), seconds)  # type: ignore[attr-defined]
            else:
                result = platform_profile.databricks_profile(self._discovery_client(conn),  # type: ignore[attr-defined]
                                                             str(conn.get("host") or ""), statement)
        except auth.RemoteNotAuthorized as exc:
            return redact.walk(out | {"ok": False, "refused": True, "error": str(exc)})
        except platform_profile.ProfileUnavailable as exc:
            return redact.walk(out | {"ok": False, "error": str(exc)})
        return redact.walk(out | {"ok": True} | result)

    def platform_sql_select(self, connection: str, parts: list[str]) -> dict[str, Any]:
        """``SELECT * FROM <table> LIMIT 100`` for the connection's platform, its names quoted. Runs nothing."""
        conn, _, _ = self._connection(str(connection))  # type: ignore[attr-defined]
        platform = _dialect(conn)
        return {"sql": select_sql(platform, parts) + ";", "dialect": platform}


STOP_WATCH_SECONDS = 0.1  # how often a running platform statement checks for a Stop its session missed


def _cancel_when_stopped(run: Any, session: Any, done: threading.Event) -> None:
    """While the statement runs: once the run is stopped, cancel it on the session, again until the session
    takes it (a session with no cell running yet answers False). Ends when execute returns."""
    while not done.wait(STOP_WATCH_SECONDS):
        if not run.stop_reason or run.cancel_sent:
            continue
        try:
            if session.cancel():
                run.cancel_sent = True
                return
        except Exception as exc:  # noqa: BLE001 - the run reports how it ended either way
            print(f"sql: couldn't cancel on the warehouse: {type(exc).__name__}", file=sys.stderr)
            return
