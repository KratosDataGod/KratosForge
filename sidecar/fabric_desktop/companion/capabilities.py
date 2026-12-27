"""What a paired phone can call (MC-005): PC status, the run feed, one run, changes since a
version, cancel, the items allowed from the phone (allowlist.py), and starting one of them.

These live in a registry of their own (``companion_registry``), never in the one AI tools use, so
no AI tool sees them. Each is marked ``companion=True``. Reading is READ_METADATA; cancel and
start are RUN_SAVED_ITEMS, and the channel (channel.py) proves the phone's operational key signed
each one before it gets here.

Cancel goes only to the run type's own cancel on this PC (SQL runs, notebook batches, pipelines).
A Fabric job is never cancelled from the phone in this release: that would reach Fabric, which
needs its own approval, so its row says it can't be cancelled here.
"""

from __future__ import annotations

import re
from typing import Any, Callable

from .. import __version__
from ..integrations import scope
from ..integrations.core import CallContext, IntegrationError
from ..integrations.permissions import PermissionAuthorizer
from ..integrations.registry import Capability, Registry, schema
from ..integrations.store import IntegrationStore
from .allowlist import AllowList, NotAllowed
from .feed import RunFeed

RUN_ID = {"type": "string", "maxLength": 200}
# Cancel calls the run type's own method with the run's native id. Only these kinds.
_CANCEL: dict[str, Callable[[Any, str], Any]] = {
    "sql": lambda svc, native: svc.sql_cancel(native),
    "notebooks": lambda svc, native: svc.notebook_batch_stop(native),
    "pipeline": lambda svc, native: svc.pipeline_run_cancel(native),
}
_CLAUSE = re.compile(r"^[^:\n]{1,80}")


def feed_of(svc: Any) -> RunFeed:
    """One feed per engine, so versions mean the same thing on every call."""
    feed = getattr(svc, "_companion_feed", None)
    if feed is None:
        feed = RunFeed(svc)
        svc._companion_feed = feed
    return feed


def for_phone(row: dict[str, Any]) -> dict[str, Any]:
    """A feed row as the phone gets it. A failed SQL run says only the first clause of its error
    ("Binder Error"): the rest can repeat values from the data. A Fabric job can't be cancelled here."""
    out = dict(row)
    if out["kind"] == "sql" and out["message"]:
        match = _CLAUSE.match(out["message"])
        out["message"] = match.group(0).strip() if match else ""
    if out["kind"] not in _CANCEL:
        out["can_cancel"] = False
    return out


def _rows(answer: dict[str, Any]) -> dict[str, Any]:
    return answer | {"runs": [for_phone(r) for r in answer["runs"]]}


def get_pc_status(svc: Any, ctx: CallContext) -> dict[str, Any]:
    feed = feed_of(svc)
    listed = feed.list(limit=200, active_only=True)
    return {"version": __version__, "active_runs": len(listed["runs"]), "sources": listed["sources"]}


def list_runs(svc: Any, ctx: CallContext, limit: int = 50, active_only: bool = False) -> dict[str, Any]:
    return _rows(feed_of(svc).list(limit, active_only))


def watch(svc: Any, ctx: CallContext, since: int = 0, epoch: str = "") -> dict[str, Any]:
    return _rows(feed_of(svc).changes(since, epoch))


def get_run(svc: Any, ctx: CallContext, id: str) -> dict[str, Any]:  # noqa: A002 - the run id
    row = feed_of(svc).get(id)
    if row is None:
        raise IntegrationError("not_found", "That run isn't on this PC any more.")
    return for_phone(row)


def cancel_run(svc: Any, ctx: CallContext, id: str) -> dict[str, Any]:  # noqa: A002 - the run id
    row = feed_of(svc).get(id)
    if row is None:
        raise IntegrationError("not_found", "That run isn't on this PC any more.")
    row = for_phone(row)
    if not row["can_cancel"]:
        raise IntegrationError("unavailable", "This run can't be cancelled from the phone.",
                               details={"state": row["state"], "kind": row["kind"]})
    kind, native = id.split(":", 1)
    _CANCEL[kind](svc, native)
    after = feed_of(svc).get(id)
    return for_phone(after) if after else row | {"state": "cancelling"}


def list_runnable(svc: Any, ctx: CallContext) -> dict[str, Any]:
    return {"items": AllowList(svc).runnable()}


def start_saved(svc: Any, ctx: CallContext, item_id: str) -> dict[str, Any]:
    try:
        entry = AllowList(svc).check(item_id)
    except NotAllowed as exc:
        code = "not_found" if exc.code in ("missing", "not_allowed") else "conflict"
        raise IntegrationError(code, exc.message, details={"reason": exc.code}) from None
    svc.run_pc_schedule_now(entry["id"])
    return {"started": entry["id"], "name": entry.get("name", "")}


def capabilities() -> list[Capability]:
    runs = schema(extra=True)
    return [
        Capability("companion_get_pc_status", "PC status", "The app's version and how many runs are active.",
                   schema(), runs, "READ_METADATA", get_pc_status, companion=True, workspaces=scope.UNKNOWN),
        Capability("companion_list_runs", "Runs", "Active and recent runs on this PC, newest first.",
                   schema({"limit": {"type": "integer", "minimum": 1, "maximum": 200},
                           "active_only": {"type": "boolean"}}), runs, "READ_METADATA", list_runs,
                   companion=True, workspaces=scope.UNKNOWN),
        Capability("companion_watch", "Run changes", "The runs that changed since a version of the feed.",
                   schema({"since": {"type": "integer", "minimum": 0}, "epoch": {"type": "string", "maxLength": 64}}),
                   runs, "READ_METADATA", watch, companion=True, workspaces=scope.UNKNOWN),
        Capability("companion_get_run", "One run", "One run by its id.", schema({"id": RUN_ID}, ["id"]), runs,
                   "READ_METADATA", get_run, companion=True, workspaces=scope.UNKNOWN),
        Capability("companion_cancel_run", "Cancel a run", "Cancel a run on this PC that its run type can cancel.",
                   schema({"id": RUN_ID}, ["id"]), runs, "RUN_SAVED_ITEMS", cancel_run, read_only=False,
                   companion=True, workspaces=scope.UNKNOWN, timeout=30),
        Capability("companion_list_runnable", "Allowed items", "What the person allowed from the phone on this PC, "
                   "and whether each can start now.", schema(), runs, "READ_METADATA", list_runnable,
                   companion=True, workspaces=scope.UNKNOWN),
        Capability("companion_start_saved", "Start an allowed item", "Start an item allowed from the phone, if it "
                   "hasn't changed since.", schema({"item_id": {"type": "string", "maxLength": 64}}, ["item_id"]), runs,
                   "RUN_SAVED_ITEMS", start_saved, read_only=False, companion=True, workspaces=scope.UNKNOWN, timeout=30),
    ]


def companion_registry(store: IntegrationStore, companion_on: Callable[[], bool],
                       audit: Callable[..., Any] | None = None) -> Registry:
    """The registry the companion channel calls: only these capabilities, the phone switch, and the
    audit trail every AI tool's calls go to."""
    reg = Registry(PermissionAuthorizer(store, companion_on=companion_on))
    for cap in capabilities():
        reg.register(cap)
    if audit is None:
        from ..integrations.audit import IntegrationAudit
        audit = IntegrationAudit(store).record
    reg.audit = audit
    return reg
