"""Running now, on the Warehouse page's Monitoring tab (PB-150, WR-1142, Preview): the queries running on one
warehouse, and Stop for a session.

``wh_running`` reads ``sys.dm_exec_requests`` joined to ``sys.dm_exec_sessions`` (plus sessions that hold an open
transaction with no request, the usual blocker), as the person who signed in, on its own short connection. Fabric
shows a workspace Admin everyone's requests, and anyone else only their own; the read says which (``everyone``),
by whether ``sys.dm_exec_connections`` answers, which Fabric lets only an Admin read.

``wh_running_stop`` runs ``KILL <session>`` on its own connection, never the editor's, after the page's confirm.
Before it runs, the session is read again: it must still be there and still be the person the confirm named, and
it must not be one of this app's own sessions (those are cancelled in the Query tab). In a workspace marked Prod,
the warehouse's name must be typed exactly. Every stop is audited fail-closed (audit.FAIL_CLOSED): if its line
can't be written, nothing is stopped. While warehouse changes are off (``sql_warehouse_writes``, which policy
can hold), a stop is refused before it connects. Each connection gets one login try and a statement timeout, so
a stuck warehouse can't hold the engine's call. See docs/warehouse.md, "Running now".
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from . import app_settings, warehouse

METHODS = {"wh_running", "wh_running_stop"}

MAX_ROWS = 500
LOGIN_TIMEOUT_S = 15  # one try: a list read every 15 seconds doesn't wait out a resuming warehouse
QUERY_TIMEOUT_S = 30  # a stuck DMV read or KILL frees the engine's call after this
QUERY_SHOWN = 4000  # characters of a request's command shown
EDITOR = "DMS_user"  # Fabric's program_name for the portal's query editor (Learn, troubleshoot query blocking)

# Requests, and sessions that hold an open transaction with no request (a stalled blocker).
READ_SQL = """SELECT * FROM (SELECT TOP (500) r.session_id, r.request_id, r.start_time, r.total_elapsed_time,
    r.status, r.command, r.blocking_session_id, r.wait_type, r.open_transaction_count, s.login_name, s.program_name,
    CASE WHEN r.session_id = @@SPID THEN 1 ELSE 0 END AS is_reader
FROM sys.dm_exec_requests AS r
JOIN sys.dm_exec_sessions AS s ON r.session_id = s.session_id
ORDER BY r.total_elapsed_time DESC) AS running
UNION ALL
SELECT * FROM (SELECT TOP (500) s.session_id, NULL AS request_id, s.last_request_start_time AS start_time,
    NULL AS total_elapsed_time, s.status, NULL AS command, 0 AS blocking_session_id, NULL AS wait_type,
    s.open_transaction_count, s.login_name, s.program_name, 0 AS is_reader
FROM sys.dm_exec_sessions AS s
WHERE s.open_transaction_count > 0
  AND NOT EXISTS (SELECT 1 FROM sys.dm_exec_requests AS r2 WHERE r2.session_id = s.session_id)
ORDER BY s.last_request_start_time) AS idle"""
ME_SQL = "SELECT s.login_name, s.program_name FROM sys.dm_exec_sessions AS s WHERE s.session_id = @@SPID"
ADMIN_SQL = "SELECT COUNT(*) FROM sys.dm_exec_connections"
SESSION_SQL = "SELECT s.login_name, s.program_name FROM sys.dm_exec_sessions AS s WHERE s.session_id = ?"

NOT_ADMIN = ("Only a workspace Admin can stop someone's session in Fabric, so session {session} wasn't stopped.")
GONE = "Session {session} has already ended, so there was nothing to stop."
SOMEONE_ELSE = ("Session {session} now belongs to {now}, not {named}, so it wasn't stopped. Refresh the list and "
                "check it again.")
OWN = ("Session {session} is this app's own query. Cancel it in the Query tab instead.")
WRITES_OFF = "Stopping a session changes the warehouse, and warehouse changes are turned off in Settings > SQL{by}."
WRITES_OFF_NEXT = {"": " Turn them on there to stop a session.", " by your organization": " Ask IT if you need to stop sessions."}
PROD = ("{workspace} is a Prod workspace, so a session is stopped only after you type the warehouse's name, "
        "{name}, exactly to confirm. Nothing was stopped.")


def _writes() -> tuple[bool, str]:
    """Whether warehouse changes are allowed (the sql_warehouse_writes setting, which policy can hold off), and
    " by your organization" when policy is what turned them off."""
    setting = app_settings.load()["sql_warehouse_writes"]
    return bool(setting["value"]), " by your organization" if setting["source"] == "policy" else ""


def _session(value: Any) -> int:
    """A session id as an int, 1 to 32767 (a smallint, as SQL Server numbers them)."""
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value <= 32767:
        raise ValueError("Pick a session to stop.")
    return value


def _iso(value: Any) -> str | None:
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()
    return None if value is None else str(value)


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _from(program: str, this_app: bool) -> str:
    if this_app:
        return "KratosForge"
    if program == EDITOR:
        return "Fabric query editor"
    return program


def shaped(raw: list[Any], me: tuple[str, str], now: datetime) -> list[dict[str, Any]]:
    """The rows the page shows, longest-running first, without the read's own request."""
    login, program = me
    rows = []
    for r in raw:
        (session, request, started, elapsed, status, command, blocked_by, wait, open_tx, who, prog, reader) = r
        if reader:
            continue
        who, prog = _text(who), _text(prog)
        mine = bool(login) and who.lower() == login.lower()
        this_app = mine and bool(program) and prog == program
        if elapsed is None and isinstance(started, datetime):
            begun = started if started.tzinfo else started.replace(tzinfo=timezone.utc)
            elapsed = max(0, int((now - begun).total_seconds() * 1000))
        text = _text(command)
        rows.append({"session": int(session), "request": request, "started": _iso(started),
                     "elapsed_ms": int(elapsed) if elapsed is not None else None,
                     "status": "idle" if request is None else ("blocked" if blocked_by else "running"),
                     "blocked_by": int(blocked_by or 0), "wait_type": _text(wait), "open_transactions": int(open_tx or 0),
                     "who": who, "mine": mine, "this_app": this_app, "from": _from(prog, this_app),
                     "query": text[:QUERY_SHOWN], "query_cut": len(text) > QUERY_SHOWN})
    waiting: dict[int, int] = {}
    for row in rows:
        if row["blocked_by"]:
            waiting[row["blocked_by"]] = waiting.get(row["blocked_by"], 0) + 1
    for row in rows:
        row["blocking"] = waiting.get(row["session"], 0)
    rows.sort(key=lambda row: -(row["elapsed_ms"] or 0))
    return rows[:MAX_ROWS]


class WarehouseRunningMixin:
    # The connection maker: tests replace it with a fake, so nothing here reaches Fabric in them.
    def _wh_running_connect(self, workspace_id: str, item_id: str, kind: str) -> tuple[Any, str]:
        """One connection, tried once, in the engine's process: unlike the query worker's, it doesn't wait out a
        warehouse that is resuming (the next read, or Stop again, tries again)."""
        end = warehouse.resolve(self.fabric, {"workspace_id": workspace_id, "item_id": item_id, "kind": kind})  # type: ignore[attr-defined]
        con = warehouse.connect(end.server, end.database, self.auth.warehouse_token(), login_timeout=LOGIN_TIMEOUT_S)  # type: ignore[attr-defined]
        return con, end.database

    def _wh_running_use(self, workspace_id: str, item_id: str, kind: str,
                        work: Callable[[Any, str], dict[str, Any]]) -> dict[str, Any]:
        con, name = self._wh_running_connect(workspace_id, item_id, kind)
        try:
            con.timeout = QUERY_TIMEOUT_S
            con.autocommit = True  # a read holds no transaction open, and KILL can't run inside one
            return work(con, name)
        finally:
            con.close()

    def wh_running(self, workspace_id: str, item_id: str, kind: str = "warehouse") -> dict[str, Any]:
        """``{warehouse, everyone, prod, stop_allowed, stop_off, rows, updated}``: what runs on the warehouse now, read-only. ``prod`` says
        the workspace is marked Prod on this PC, so a stop there asks for the warehouse's name.
        ``stop_allowed`` is False while warehouse changes are off (``stop_off`` says so)."""
        prod = self._prod_marked(workspace_id)  # type: ignore[attr-defined]
        allowed, by = _writes()

        def read(con: Any, name: str) -> dict[str, Any]:
            cur = con.cursor()
            me = cur.execute(ME_SQL).fetchone() or ("", "")
            try:
                cur.execute(ADMIN_SQL).fetchall()
                everyone = True
            except Exception:  # noqa: BLE001 - Fabric refuses this view to anyone but a workspace Admin
                everyone = False
            raw = cur.execute(READ_SQL).fetchall()
            now = datetime.now(timezone.utc)
            return {"warehouse": name, "everyone": everyone, "prod": prod, "stop_allowed": allowed,
                    "stop_off": "" if allowed else WRITES_OFF.format(by=by) + WRITES_OFF_NEXT[by], "updated": now.isoformat(),
                    "rows": shaped(raw, (_text(me[0]), _text(me[1])), now)}
        return self._wh_running_use(workspace_id, item_id, kind, read)

    def wh_running_stop(self, workspace_id: str, item_id: str, session: int, who: str, kind: str = "warehouse",
                        confirm: bool = False, confirm_name: str = "") -> dict[str, Any]:
        """Stop session ``session``, which the confirm showed as ``who``'s: ``KILL``, on a connection of its own."""
        number = _session(session)
        if confirm is not True:
            raise PermissionError("Stopping a session rolls back its work, so it needs your confirm.")
        allowed, by = _writes()
        if not allowed:  # checked before any connection: a read-only warehouse page stops nothing
            raise PermissionError(WRITES_OFF.format(by=by) + WRITES_OFF_NEXT[by] + " Nothing was stopped.")
        prod = self._prod_marked(workspace_id)  # type: ignore[attr-defined]

        def stop(con: Any, name: str) -> dict[str, Any]:
            if prod and confirm_name != name:  # exactly, as every other Prod confirm
                raise PermissionError(PROD.format(workspace=self._wh_running_workspace(workspace_id), name=name))
            cur = con.cursor()
            me = cur.execute(ME_SQL).fetchone() or ("", "")
            found = cur.execute(SESSION_SQL, number).fetchone()
            if not found:
                return {"session": number, "stopped": False, "note": GONE.format(session=number)}
            now_who, program = _text(found[0]), _text(found[1])
            if now_who.lower() != str(who or "").lower():
                raise PermissionError(SOMEONE_ELSE.format(session=number, now=now_who, named=who))
            if now_who.lower() == _text(me[0]).lower() and program == _text(me[1]):
                raise PermissionError(OWN.format(session=number))
            try:
                cur.execute(f"KILL {number}")  # an int checked above, never text from the caller
            except Exception as exc:
                if "permission" in str(exc).lower() or "(6102)" in str(exc):
                    raise PermissionError(NOT_ADMIN.format(session=number)) from exc
                if "(6106)" in str(exc):  # it ended between the re-read and KILL
                    return {"session": number, "stopped": False, "note": GONE.format(session=number)}
                raise
            return {"session": number, "stopped": True, "warehouse": name}
        return self._wh_running_use(workspace_id, item_id, kind, stop)

    def _wh_running_workspace(self, workspace_id: str) -> str:
        found = next((w for w in self.fabric.list_workspaces() if w.get("id") == workspace_id), None)  # type: ignore[attr-defined]
        return str((found or {}).get("displayName") or "") or workspace_id
