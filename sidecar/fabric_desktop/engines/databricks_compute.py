"""Databricks compute: clusters and SQL warehouses, read only (Preview; tested against fakes, not a live workspace).

DBX-005's first increment. Every request is a GET, so nothing here starts, stops, resizes or edits a
cluster or a warehouse, and nothing bills DBUs:

    Clusters API          GET /api/2.1/clusters/list     all-purpose clusters (job clusters left out)
    SQL Warehouses API    GET /api/2.0/sql/warehouses    every warehouse you can see

It builds on workspace discovery (databricks_discovery.py), which already reads each cluster's and
warehouse's name, state, runtime and auto-stop, and adds what discovery doesn't say:

- the node type and the number of workers of a cluster, and what its state means for billing;
- a Databricks Connect verdict per cluster, from dbconnect.py's own rule (the runtime lines it has a
  pinned client for): ``compatible``, ``needs_newer_runtime`` with the lowest line that would work, or
  ``unknown`` when the runtime can't be read (a custom image, a missing version) or is newer than this
  version knows. A runtime is never guessed. A SQL warehouse runs SQL, not Databricks Connect, so its
  verdict is ``not_applicable``;
- paging with the API's ``page_token`` up to ``cap`` items, saying when the list was cut there.

Requests go through databricks_sql.Client, so they carry its sign-in, its retries (retrying.send_remote)
and its refusal messages, which never quote a token. Each list is read on its own: one you can't
read (a 403, say) says why, and the other still comes back. A failed sign-in stops at the first.
"""

from __future__ import annotations

from typing import Any, Callable

from ..paging import Pages, PagingError
from .contract import Unsupported
from .databricks_auth import DatabricksAuthError
from .databricks_discovery import CONNECT_MODES, OddReply, _object, _text, cluster_row, warehouse_row
from .databricks_sql import Client, DatabricksError

SCHEMA = "databricks-compute@1"
CLUSTERS = "/api/2.1/clusters/list"
WAREHOUSES = "/api/2.0/sql/warehouses"
LIST_CAP = 1000            # items read per list, across pages; more is reported as cut, never hidden
CLUSTER_PAGE_SIZE = 100    # the Clusters API's largest page
MAX_LIST_PAGES = 50        # pages read per list, kept or not; more is reported as cut
PARTS = ("clusters", "warehouses")
_LABELS = {"clusters": "clusters", "warehouses": "SQL warehouses"}

COMPATIBLE = "compatible"
NEEDS_NEWER = "needs_newer_runtime"
UNKNOWN = "unknown"
NOT_APPLICABLE = "not_applicable"

# What each documented state means for the person: whether it bills now, and what starting it takes.
_STARTS_WITH_CONFIRM = "Starting it bills DBUs, so KratosForge would ask you first. This list never starts it."
CLUSTER_STATES = {
    "PENDING": "Starting. It bills DBUs once it runs.",
    "RUNNING": "Running, so it bills DBUs until it stops or auto-terminates.",
    "RESTARTING": "Restarting. It bills DBUs while it runs.",
    "RESIZING": "Changing its number of workers. It bills DBUs while it runs.",
    "TERMINATING": "Stopping.",
    "TERMINATED": f"Stopped. {_STARTS_WITH_CONFIRM}",
    "ERROR": "Databricks reports an error. Look at the cluster's event log in Databricks.",
    "UNKNOWN": "Databricks doesn't know its state yet. Check it again in a minute.",
}
WAREHOUSE_STATES = {
    "STARTING": "Starting. It bills DBUs once it runs.",
    "RUNNING": "Running, so it bills DBUs until it auto-stops or someone stops it.",
    "STOPPING": "Stopping.",
    "STOPPED": f"Stopped. {_STARTS_WITH_CONFIRM}",
    "DELETING": "Being deleted.",
    "DELETED": "Deleted. Nothing can run on it.",
}


def _state_note(state: str, notes: dict[str, str]) -> str:
    if state in notes:
        return notes[state]
    if not state:
        return "Databricks gave no state. Check it in the Databricks UI."
    return f"Databricks reported a state this version of KratosForge doesn't know ({state[:64]}). Check it in the Databricks UI."


def _lines() -> list[tuple[int, int]]:
    """The runtime lines Databricks Connect works with here: dbconnect's pinned clients, lowest first."""
    from . import dbconnect
    return sorted(dbconnect.runtime_line(f"{line}.") for line in dbconnect.supported_lines())


def _verdict(verdict: str, reason: str = "", minimum: str = "") -> dict[str, str]:
    return {"verdict": verdict, "minimum_runtime": minimum, "reason": reason}


def connect_verdict(spark_version: str) -> dict[str, str]:
    """Whether Databricks Connect in this version can use a cluster on ``spark_version``, by its runtime
    alone: the line must be one dbconnect.py has a pinned client for (dbconnect.check's rule). A version
    that can't be read, or a line newer than the newest known, is ``unknown``: never guessed."""
    from . import dbconnect

    lines = _lines()
    names = ["%d.%d" % line for line in lines]
    known = f"{', '.join(names[:-1])} and {names[-1]}" if len(names) > 1 else "".join(names)
    if not lines:
        return _verdict(UNKNOWN, "This version of KratosForge has no Databricks Connect client to compare with. "
                                 "Update KratosForge.")
    if not spark_version:
        return _verdict(UNKNOWN, "Databricks gave no runtime version for this cluster, so KratosForge can't tell. "
                                 "Check the cluster's runtime in Databricks.")
    try:
        line = dbconnect.runtime_line(spark_version)
    except Unsupported:
        return _verdict(UNKNOWN, f"KratosForge can't read the runtime version {spark_version}, so it doesn't guess. "
                                 "A custom image may need checking by hand. Check the cluster's runtime in Databricks.")
    name = "%d.%d" % line
    if line in lines:
        return _verdict(COMPATIBLE)
    if line > lines[-1]:
        return _verdict(UNKNOWN, f"Databricks Runtime {name} is newer than this version of KratosForge knows "
                                 f"(it supports {known}). Update KratosForge to check it.")
    minimum = "%d.%d" % min(x for x in lines if x > line)
    return _verdict(NEEDS_NEWER, f"Databricks Connect here works with Databricks Runtime {known}, not {name}. "
                                 f"Move the cluster to {minimum} or later, or pick another cluster.", minimum)


def _workers(c: dict[str, Any]) -> str:
    scale = c.get("autoscale")
    if isinstance(scale, dict) and scale.get("min_workers") is not None and scale.get("max_workers") is not None:
        return f"{_text(scale['min_workers'])} to {_text(scale['max_workers'])}"
    return _text(c.get("num_workers")) if c.get("num_workers") is not None else ""


def compute_cluster(c: dict[str, Any]) -> dict[str, Any]:
    """One cluster: discovery's row, with its node type, workers, state note and Connect verdict."""
    row = cluster_row(c)
    del row["connect"]   # discovery's yes or no, replaced by the verdict below
    mode = _text(c.get("data_security_mode"))
    access = [] if mode in CONNECT_MODES else [
        (f"Its access mode ({mode or 'not set'}) has no Unity Catalog, and Databricks Connect needs Dedicated or "
         "Standard access mode. Change the access mode in Databricks, or pick another cluster.")]
    return row | {"kind": "cluster", "state_note": _state_note(row["state"], CLUSTER_STATES), "access_ok": not access,
                  "node_type": _text(c.get("node_type_id")), "driver_node_type": _text(c.get("driver_node_type_id")),
                  "workers": _workers(c), "connect": connect_verdict(row["spark_version"]),
                  "notes": row["notes"] + access}


def compute_warehouse(w: dict[str, Any]) -> dict[str, Any]:
    """One SQL warehouse: discovery's row, with its channel, state note and a Connect verdict of not_applicable."""
    row = warehouse_row(w)
    channel = w.get("channel")
    channel = channel if isinstance(channel, dict) else {}
    return row | {"kind": "warehouse", "state_note": _state_note(row["state"], WAREHOUSE_STATES),
                  "spark_version": "", "channel": _text(channel.get("name")),
                  "dbsql_version": _text(channel.get("dbsql_version")),
                  "connect": _verdict(NOT_APPLICABLE, "A SQL warehouse runs SQL, not Databricks Connect. "
                                                      "Use the Databricks SQL warehouse engine for it.")}


class Compute:
    """``client`` is databricks_sql.Client (tests pass one over a fake HTTP session). Only reads."""

    def __init__(self, client: Client, cap: int = LIST_CAP):
        if cap < 1:
            raise ValueError("cap is at least 1")
        self.client = client
        self.cap = cap

    def _list(self, path: str, key: str, params: dict[str, str],
              keep: Callable[[Any], bool] = lambda _: True) -> tuple[list[Any], bool]:
        """Up to ``cap`` items of a paged list that ``keep`` accepts, and whether there were more. Items
        ``keep`` drops don't count toward the cap. Pages are followed with the API's next_page_token, and
        paging.Pages stops a token sent twice. At most MAX_LIST_PAGES pages are read."""
        items: list[Any] = []
        token = ""
        pages = Pages(f"{self.client.host}{path}")
        for read in range(1, MAX_LIST_PAGES + 1):
            page = _object(self.client.get(path, params | ({"page_token": token} if token else {})), "a page of the list")
            found = page.get(key) or []
            if not isinstance(found, list):
                raise OddReply(f"the {key} in a page aren't a list")
            items += [x for x in found if keep(x)]
            token = str(page.get("next_page_token") or "")
            if len(items) >= self.cap or not token or read == MAX_LIST_PAGES:
                return items[:self.cap], len(items) > self.cap or bool(token)
            try:
                pages.follow(token)
            except PagingError as exc:
                raise DatabricksError(str(exc)) from None
        raise AssertionError("unreachable: the last page always returns")

    def _clusters(self) -> tuple[list[dict[str, Any]], bool]:
        found, cut = self._list(CLUSTERS, "clusters", {"page_size": str(CLUSTER_PAGE_SIZE)},
                                lambda c: str(_object(c, "a cluster").get("cluster_source") or "") != "JOB")
        return [compute_cluster(c) for c in found], cut

    def _warehouses(self) -> tuple[list[dict[str, Any]], bool]:
        found, cut = self._list(WAREHOUSES, "warehouses", {})
        return [compute_warehouse(w) for w in found], cut

    def run(self) -> dict[str, Any]:
        readers = {"clusters": self._clusters, "warehouses": self._warehouses}
        parts: dict[str, Any] = {}
        signed_out = ""
        for name in PARTS:
            if signed_out:
                parts[name] = {"ok": False, "skipped": True, "error": signed_out}
                continue
            try:
                value, cut = readers[name]()
            except DatabricksAuthError as exc:
                signed_out = str(exc)
                parts[name] = {"ok": False, "error": signed_out}
            except DatabricksError as exc:
                parts[name] = {"ok": False, "status": exc.status, "error": f"Couldn't list the {_LABELS[name]}. {exc}"}
                if exc.status == 401:   # the sign-in was refused, so the next list isn't sent with it
                    signed_out = parts[name]["error"]
            except (OddReply, TypeError, AttributeError) as exc:   # a list where an object belongs, say
                why = str(exc) if isinstance(exc, OddReply) else "a value isn't the type the API documents"
                parts[name] = {"ok": False, "error": f"Databricks answered in a shape KratosForge doesn't know ({why}). "
                                                     "Try again, or check the list in the Databricks UI."}
            else:
                parts[name] = {"ok": True, "value": value, "truncated": cut,
                               "note": (f"Not all are shown. KratosForge reads up to {self.cap:,} of them, from at most "
                                        f"{MAX_LIST_PAGES} pages. Narrow the list in Databricks to see the rest.") if cut else ""}
        return {"schema": SCHEMA, "host": self.client.host, "signed_in": not signed_out, "cap": self.cap,
                "parts": parts, "started": False}
