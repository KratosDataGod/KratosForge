"""Optimization assessment of a workspace or a capacity (OE-001), and sharing it (OE-004).

``optimization_assess`` reads, in this order and nothing else: the workspace (or the workspaces on
a capacity that the signed-in person can see), its items, the definitions of its notebooks and
pipelines (getDefinition), and their job history. No Fabric job starts and nothing is written to
Fabric or OneLake. Imported usage files and the cost settings on this PC give CU and price.
``demo=True`` runs the labelled demonstration fixture instead, with no Fabric call at all.

The result carries no notebook code or pipeline JSON beyond the evidence each opportunity cites.

``optimization_share`` adds an assessment made on this PC to the central Optimize lakehouse, through
Optimize's writer and its ask: nothing is written until the person confirms exactly the rows shown. The
rows are rebuilt here from the assessment this PC kept, never taken from the app. See docs/optimize/engine.md.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from . import jsonfile, xray_service
from .opportunities import assess, fixture, inventory, share
from .redact import describe

_log = logging.getLogger(__name__)

_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
MAX_WORKSPACES = 25  # per capacity assessment; the result says when more were left out
MAX_ITEMS = 300  # definitions and histories read per workspace
WORKERS = 4
MAX_CALLS = 1500  # Fabric reads per assessment, all workspaces together
MAX_SECONDS = 240.0  # wall time for those reads; what's left unread is reported, never guessed
KEPT = 5  # assessments kept in memory on this PC to share; an older one is assessed again
_kept_lock = threading.Lock()
MIN_DAYS, MAX_DAYS = 1, 90
METHODS = {"optimization_assess", "optimization_share", "optimization_share_preview"}


class _Budget:
    """How many Fabric reads one assessment may still make, and until when. Shared by the workers."""

    def __init__(self, calls: int, seconds: float):
        self.calls, self.deadline, self.used = calls, time.monotonic() + seconds, 0
        self.spent = False
        self._lock = threading.Lock()

    def take(self) -> bool:
        with self._lock:
            if self.used >= self.calls or time.monotonic() >= self.deadline:
                self.spent = True
                return False
            self.used += 1
            return True

    def report(self) -> dict[str, Any]:
        return {"max_calls": self.calls, "max_seconds": MAX_SECONDS, "calls": self.used, "reached": self.spent}


def _guid(value: Any, what: str) -> str:
    text = str(value or "")
    if not _GUID.fullmatch(text):
        raise ValueError(f"Pick a {what}: its Fabric id is needed.")
    return text.lower()


class OpportunitiesMixin:
    def optimization_assess(self, workspace_id: str = "", capacity_id: str = "", days: int = 30,
                            demo: bool = False) -> dict[str, Any]:
        """Find optimization opportunities in one workspace, or in every workspace on a capacity you can see.

        Reads only. With ``demo`` the demonstration fixture is assessed instead, labelled as a fixture."""
        result = self._optimization_assess(workspace_id, capacity_id, days, demo)
        if not demo:  # only a person's own assessment takes one of the slots kept for sharing
            result["share_id"] = self._keep_assessment(result)
        return result

    def _optimization_assess(self, workspace_id: str = "", capacity_id: str = "", days: int = 30,
                             demo: bool = False, *,
                             inspect: Callable[[dict[str, Any]], dict[str, Any]] | None = None) -> dict[str, Any]:
        """optimization_assess, plus assess.assess's ``inspect`` hook for in-process callers
        (excellence_assess). Not an RPC method: a callable can't come over JSON."""
        if demo:
            d = fixture.load()
            return assess.assess([d["source"]], usage_imports=d["usage_imports"],
                                 price=d["price"] | {"source": "demonstration fixture price"}, now=d["now"], days=30,
                                 scope={"kind": "demo"}, fixture=True, inspect=inspect)
        days = min(max(int(days), MIN_DAYS), MAX_DAYS)
        fabric = self.fabric  # type: ignore[attr-defined]
        truncated = 0
        if workspace_id:
            ws = _guid(workspace_id, "workspace")
            got = fabric.get_workspace(ws)
            workspaces = [{"id": got.get("id") or ws, "displayName": got.get("displayName") or "",
                           "capacityId": got.get("capacityId")}]
            scope = {"kind": "workspace", "workspace_id": ws}
        elif capacity_id:
            cap = _guid(capacity_id, "capacity")
            on = [w for w in fabric.list_workspaces() if str(w.get("capacityId") or "").lower() == cap]
            on.sort(key=lambda w: str(w.get("displayName") or "").lower())
            truncated = max(len(on) - MAX_WORKSPACES, 0)
            workspaces = on[:MAX_WORKSPACES]
            scope = {"kind": "capacity", "capacity_id": cap,
                     "note": "Only the workspaces you can see on this capacity are read."}
        else:
            raise ValueError("Pick a workspace or a capacity to assess.")
        budget = _Budget(MAX_CALLS, MAX_SECONDS)
        sources = [self._opportunity_source(fabric, w, budget) for w in workspaces]
        cost = self._cost_settings()  # type: ignore[attr-defined]
        saved = (self._settings().get("cost") or {})  # type: ignore[attr-defined]
        price = {"price_per_cu_hour": cost.get("price_per_cu_hour"), "currency": cost.get("currency"),
                 "source": "the price set in Optimize > Cost and savings" if saved.get("price_per_cu_hour")
                 else "the default list price, not your contract price"}
        result = assess.assess(sources, usage_imports=self._usage.all(), price=price,  # type: ignore[attr-defined]
                               now=dt.datetime.now(dt.timezone.utc), days=days, scope=scope, inspect=inspect,
                               xray=self._assess_xray(ids := {str(w.get("id") or "").lower() for w in workspaces}),
                               models=self._assess_models(ids))
        result["scope"]["workspaces_left_out"] = truncated
        result["scope"]["budget"] = budget.report()
        if budget.spent:
            result["scope"]["note"] = (f"The read budget ({MAX_CALLS} Fabric calls or {MAX_SECONDS:.0f} s) ran out; "
                                       "items past it are listed as not read. Assess fewer workspaces to cover them.")
        return result

    def _assess_xray(self, workspace_ids: set[str]) -> dict[str, Any] | None:
        """The last Estate X-ray scan's findings in the assessed workspaces, without the ones dismissed or
        removed on this PC, so the assessment lists them without scanning again (OE-022). None without a scan."""
        scan = self._xray_saved()  # type: ignore[attr-defined]
        if not scan:
            return None
        gone = set(self._xray_kept("xray_dismissed")) | set(self._xray_kept("xray_removed", str))  # type: ignore[attr-defined]
        stats = scan.get("table_stats")
        return {"scanned": scan.get("scanned"),
                "findings": [f for f in scan.get("findings") or []
                             if str(f.get("workspace_id") or "").lower() in workspace_ids
                             and xray_service._finding_id(f) not in gone],
                "table_stats": [t for t in stats if isinstance(t, dict)
                                and str(t.get("workspace_id") or "").lower() in workspace_ids]
                if isinstance(stats, list) else []}

    def _assess_models(self, workspace_ids: set[str]) -> list[dict[str, Any]]:
        """The last best practices check of each semantic model in the assessed workspaces, as kept on this PC
        (model_bpa_service). A file that can't be read, or doesn't say which model it's about, is left out."""
        folder = self._bpa_dir  # type: ignore[attr-defined]
        out = []
        for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            try:
                got = jsonfile.read_json(path, None)
            except (OSError, ValueError) as exc:
                _log.info("A best practices check kept on this PC couldn't be read (%s): %s", path.name, describe(exc))
                continue
            if not isinstance(got, dict):
                continue
            if not got.get("workspace_id") and len(path.stem) == 72:  # kept before checks said whose they are:
                got = got | {"workspace_id": path.stem[:36], "model_id": path.stem[36:]}  # the name is both ids
            if str(got.get("workspace_id") or "").lower() in workspace_ids:
                out.append(got)
        return out

    def optimization_share(self, share_id: str, approve: bool = False, confirm: str = "") -> dict[str, Any]:
        """Add an assessment made on this PC (its ``share_id``) to the central Optimize lakehouse.

        Without ``approve`` it writes nothing and raises with what it would add and ``confirm``; it writes
        only with ``approve`` and that ``confirm`` (Optimize's ask, optimize_service._optimize_share_analysis).
        A demonstration fixture is never shared, and has no share_id."""
        return self._optimize_share_analysis(share.analysis_rows(self._kept(share_id)),  # type: ignore[attr-defined]
                                             "this assessment", approve=approve, confirm=confirm)

    def optimization_share_preview(self, share_id: str) -> dict[str, Any]:
        """What sharing this assessment would add (findings, recommendations, items, workspaces), the
        engine's own sentence saying so (``text``, without the ask's "Confirm to continue") and the
        ``confirm`` that shares exactly those rows.
        Writes nothing: it is optimization_share's ask, returned instead of raised, for the Share dialog.
        With no findings there is nothing to share, and no ``confirm``."""
        rows = share.analysis_rows(self._kept(share_id))
        active = self.optimize_registry.active() or {}  # type: ignore[attr-defined]
        where = {"lakehouse": active.get("lakehouse_name") or "", "connected": bool(self.central_lakehouse()),  # type: ignore[attr-defined]
                 "access": active.get("access") or ""}
        try:
            out = self._optimize_share_analysis(rows, "this assessment")  # type: ignore[attr-defined]
        except PermissionError as ask:
            would = getattr(ask, "would", None)
            if would is None:
                raise
            return dict(would) | where | {"text": str(getattr(ask, "what", "") or ask)}
        return out | where | {"text": ""}

    def _kept(self, share_id: str) -> dict[str, Any]:
        with _kept_lock:
            result = self._kept_assessments().get(str(share_id or ""))
        if result is None:
            raise ValueError("That assessment isn't kept on this PC any more (KratosForge restarted, or "
                             f"{KEPT} newer ones were made). Assess again, then share it.")
        return result

    def _kept_assessments(self) -> dict[str, dict[str, Any]]:
        kept: dict[str, dict[str, Any]] = self.__dict__.setdefault("_opportunity_assessments", {})
        return kept

    def _keep_assessment(self, result: dict[str, Any]) -> str:
        """Keep a real assessment in memory, newest last, so sharing rebuilds its rows here."""
        share_id = share.run_id(result)
        with _kept_lock:
            kept = self._kept_assessments()
            kept.pop(share_id, None)
            kept[share_id] = result
            while len(kept) > KEPT:
                kept.pop(next(iter(kept)))
        return share_id

    def _opportunity_source(self, fabric: Any, workspace: dict[str, Any], budget: _Budget) -> dict[str, Any]:
        """One workspace's items, definitions and job history. A failed read is recorded, never raised,
        so one unreadable item doesn't stop the assessment."""
        ws = str(workspace.get("id") or "")
        if not budget.take():
            return {"workspace": workspace, "items": [], "problem": "Not read: the assessment's read budget ran out."}
        try:
            items = fabric.list_items(ws)
        except Exception as exc:  # noqa: BLE001 - the workspace is reported as unread
            return {"workspace": workspace, "items": [], "problem": f"Its items couldn't be listed: {describe(exc)}"}
        wanted = [it for it in items if it.get("type") in inventory.ANALYZED][:MAX_ITEMS]

        def definition(it: dict[str, Any]) -> tuple[str, dict[str, Any]]:
            if not budget.take():
                return it["id"], {"error": "Not read: the assessment's read budget ran out.", "limit": "budget"}
            try:
                fmt = "ipynb" if it.get("type") == "Notebook" else None
                return it["id"], fabric.get_item_definition(ws, it["id"], fmt)
            except Exception as exc:  # noqa: BLE001 - recorded on the workload
                return it["id"], {"error": describe(exc)}

        def history(it: dict[str, Any]) -> tuple[str, list[dict[str, Any]] | None]:
            if not budget.take():
                return it["id"], None
            try:
                return it["id"], fabric.list_job_instances(ws, it["id"])
            except Exception:  # noqa: BLE001 - None means "not read", which the workload shows
                return it["id"], None

        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            definitions = dict(pool.map(definition, wanted))
            jobs = dict(pool.map(history, wanted))
        past = [it for it in items if it.get("type") in inventory.ANALYZED][MAX_ITEMS:]
        for it in past:  # not read: say why, rather than a bare "wasn't read"
            definitions[it["id"]] = {"error": f"Not read, because only the first {MAX_ITEMS} notebooks and pipelines are "
                                              "read in one assessment.", "limit": "cap"}
        left = len(past)
        return {"workspace": workspace, "items": items, "definitions": definitions, "jobs": jobs,
                "problem": f"{left} item(s) past the first {MAX_ITEMS} weren't read." if left > 0 else None}
