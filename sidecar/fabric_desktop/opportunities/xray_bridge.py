"""Estate X-ray findings as opportunities (OE-022), so one assessment lists them beside the workload
analyzers without scanning OneLake again.

X-ray reads each Delta table's log (xray.py); this module only reshapes a finished scan's findings.
A lakehouse isn't a scheduled workload, so these opportunities claim no run time or CU (``affects``
is empty and nothing is counted in the totals): what compaction or a vacuum is worth isn't measured.
Tables with the same columns and row count in different lakehouses are listed as possible copies
(OE-012). Access and cost findings aren't optimization opportunities here (one names people, the other is an
estimate for this PC), and a folder that isn't Delta is a correctness problem, not waste.
"""

from __future__ import annotations

from typing import Any

from . import model

SOURCE = "Estate X-ray (Delta table logs read from OneLake)"
NO_CLAIM = {"basis": "storage", "note": ("No run time or capacity is claimed: what this is worth for the queries "
                                         "that read the table isn't measured.")}
KINDS = ("small_files", "vacuum", "stale", "empty", "staging")


def _lakehouse(f: dict[str, Any], role: str) -> dict[str, Any]:
    return {"workspace_id": f.get("workspace_id"), "item_id": f["lakehouse_id"], "type": "Lakehouse",
            "name": f.get("lakehouse_name") or "", "role": role}


def _table(f: dict[str, Any]) -> str:
    return f"{f['schema']}.{f['table']}" if f.get("schema") else str(f.get("table") or "")


def _open(f: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "inspect", "label": "Open the lakehouse",
            "items": [{"workspace_id": f.get("workspace_id"), "item_id": f["lakehouse_id"], "type": "Lakehouse",
                       "name": f.get("lakehouse_name") or ""}]}


def from_xray(result: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The opportunities in a finished X-ray scan (xray.Scanner's result), in X-ray's own order."""
    if not result:
        return []
    scanned = str(result.get("scanned") or "")
    out = []
    for f in result.get("findings") or []:
        if f.get("kind") in KINDS and f.get("lakehouse_id"):
            out.append(_ONE[f["kind"]](f, scanned))
    return out + duplicate_tables(result.get("table_stats") or [], scanned)


DUP_MIN_ROWS = 1000  # fewer rows than this match by chance too easily to call two tables copies
DUP_SHOWN = 20  # tables named per group; the rest are counted


def duplicate_tables(stats: list[Any], scanned: str = "") -> list[dict[str, Any]]:
    """Tables in different lakehouses with the same columns (names and types) and the same row count,
    read from each table's Delta log (OE-012). That two tables match this way doesn't prove they hold
    the same rows, so the opportunity says to compare them first."""
    groups: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for t in stats:
        if not isinstance(t, dict) or not t.get("lakehouse_id") or not isinstance(t.get("schema_fp"), str):
            continue
        rows = t.get("rows")
        if isinstance(rows, bool) or not isinstance(rows, int) or rows < DUP_MIN_ROWS:
            continue
        groups.setdefault((t["schema_fp"], rows), []).append(t)
    out = []
    for (fp, rows), found in sorted(groups.items(), key=lambda g: (-g[0][1], g[0][0])):
        ts = _physical(found)
        if len({t["lakehouse_id"] for t in ts}) < 2:
            continue
        out.append(_dup_tables(sorted(ts, key=lambda t: (str(t.get("workspace_name") or "").lower(),
                                                        str(t.get("lakehouse_name") or "").lower(), _table(t))),
                               fp, rows, scanned))
    return out


def _physical(ts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One table per Delta log. X-ray walks the folders under Tables, where a OneLake shortcut is a folder
    whose log is its target's, so a shortcut and its target read the same version, size, files and last
    write. A second load almost never matches all four; such tables are counted once (the first by
    workspace, lakehouse and name), so a shortcut is never reported as a copy. Without all four the
    tables are kept apart."""
    seen: set[tuple[Any, ...]] = set()
    out = []
    for t in sorted(ts, key=lambda t: (str(t.get("workspace_name") or "").lower(),
                                       str(t.get("lakehouse_name") or "").lower(), _table(t), t["lakehouse_id"])):
        key = (t.get("version"), t.get("bytes"), t.get("files"), t.get("last_write"))
        if all(v is not None for v in key):
            if key in seen:
                continue
            seen.add(key)
        out.append(t)
    return out


def _dup_tables(ts: list[dict[str, Any]], fp: str, rows: int, scanned: str) -> dict[str, Any]:
    lakehouses = list({t["lakehouse_id"]: t for t in ts}.values())
    workspaces = {str(t.get("workspace_id") or "") for t in ts}
    names = [f"{t.get('lakehouse_name')} / {_table(t)}" for t in ts]
    when = f" on {scanned}" if scanned else ""
    ev = [model.evidence("same_table_shape", f"{len(ts)} tables in {len(lakehouses)} lakehouses have the same "
                         f"{ts[0].get('columns')} columns (names and types) and the same {rows:,} rows",
                         SOURCE + when, schema_fp=fp, rows=rows,
                         tables=[{"workspace_id": t.get("workspace_id"), "lakehouse_id": t["lakehouse_id"],
                                  "table": _table(t), "bytes": t.get("bytes"), "files": t.get("files"),
                                  "last_write": t.get("last_write")} for t in ts[:DUP_SHOWN]])]
    if len(ts) > DUP_SHOWN:
        left = len(ts) - DUP_SHOWN
        ev.append(model.evidence("more_tables", ("1 more table wasn't listed" if left == 1 else
                                                 f"{left} more tables weren't listed")
                                 + f", because only the first {DUP_SHOWN} are.", SOURCE + when, left=left))
    if len(workspaces) > 1:
        ev.append(model.evidence("other_workspaces", f"They are in {len(workspaces)} workspaces, which may keep "
                                 "them apart on purpose (development, test and production, or separate teams).",
                                 SOURCE + when, workspaces=len(workspaces)))
    shown = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
    return model.make(
        rule="OE-DUP-TABLE", category="duplicate_processing", action="consolidate",
        title=f"{len(ts)} tables in different lakehouses look like copies of each other",
        artifacts=[_lakehouse(t, "reads") for t in lakehouses],
        current=f"{shown} have the same columns and the same {rows:,} rows.",
        problem="If they hold the same data, it's loaded, stored and kept up to date more than once.",
        evidence=ev,
        recommendation=("Compare the tables. If they hold the same rows, keep one and let the other lakehouses read "
                        "it through a OneLake shortcut instead of loading their own copy."),
        alternatives=[("Keep separate copies where they must stay apart (development, test and production, or "
                      "another team's data), and record why."),
                      "Keep a copy that is a point-in-time snapshot on purpose, and record it."],
        effort="medium", risk="medium", confidence="low" if len(workspaces) > 1 else "medium",
        validation=["Compare the tables' contents (a row hash or EXCEPT both ways), not just their counts.",
                    "Check what loads each copy and who reads it before removing any.",
                    "After switching to a shortcut, check the readers still get the data as fresh as they need."],
        rollback="Load the table again in the lakehouse that gave its copy up, from the same source.",
        source="X-ray bridge (OE-012)", next_step={
            "kind": "inspect", "label": "Open the lakehouses",
            "items": [{"workspace_id": t.get("workspace_id"), "item_id": t["lakehouse_id"], "type": "Lakehouse",
                       "name": t.get("lakehouse_name") or ""} for t in lakehouses]},
        affects=[], impact=NO_CLAIM, key=[f"{t['lakehouse_id']}/{_table(t)}" for t in ts])


def _evidence(f: dict[str, Any], scanned: str, **detail: Any) -> list[dict[str, Any]]:
    text = f"{f['title']}. {f.get('detail') or ''}".strip()
    when = f" on {scanned}" if scanned else ""
    return [model.evidence(f"xray_{f['kind']}", text, SOURCE + when, lakehouse_id=f["lakehouse_id"],
                           table=_table(f) or None, **detail)]


def _small_files(f: dict[str, Any], scanned: str) -> dict[str, Any]:
    name = _table(f)
    return model.make(
        rule="OE-XRAY-SMALL-FILES", category="storage_layout", action="optimize_in_place",
        title=f["title"], artifacts=[_lakehouse(f, "change")],
        current=f"{name} in {f.get('lakehouse_name')} is stored in {f['files']:,} small files.",
        problem="Every query on the table opens each file, so reads are slower and use more capacity.",
        evidence=_evidence(f, scanned, files=f.get("files"), bytes=f.get("bytes")),
        recommendation="Run Optimize on the table (X-ray > Optimize) to compact the files and apply V-Order.",
        alternatives=["Write fewer, larger files at the source (optimized write, or fewer partitions)."],
        effort="low", risk="low", confidence="high",
        validation=["Check no job is writing to the table while Optimize runs.",
                    "Compare a query's time on the table before and after to record the real gain."],
        rollback="Optimize changes only how the data is stored; an earlier version stays readable through time "
                 "travel until it's vacuumed.",
        source="X-ray bridge (OE-022)", next_step=_open(f), affects=[], impact=NO_CLAIM,
        key=[f"{f['lakehouse_id']}/{name}"])


def _vacuum(f: dict[str, Any], scanned: str) -> dict[str, Any]:
    name = _table(f)
    return model.make(
        rule="OE-XRAY-VACUUM", category="storage_layout", action="optimize_in_place",
        title=f["title"], artifacts=[_lakehouse(f, "change")],
        current=f"{f['title']}, in {f.get('lakehouse_name')}.",
        problem="Files no version in the kept history needs are still stored and paid for.",
        evidence=_evidence(f, scanned, versions=f.get("versions")),
        recommendation="Vacuum the table (X-ray > Vacuum). It deletes only files older than the history the table "
                       "keeps, so time travel inside it still works.",
        alternatives=["Keep the files if someone needs to restore versions older than the table's retention."],
        effort="low", risk="low", confidence="high",
        validation=["Check nobody needs a version older than the table's retention (7 days or more).",
                    "Compare the table's stored size before and after to record what was freed."],
        rollback="Files a vacuum deletes can't be put back; versions inside the kept history are unaffected.",
        source="X-ray bridge (OE-022)", next_step=_open(f), affects=[], impact=NO_CLAIM,
        key=[f"{f['lakehouse_id']}/{name}"])


def _stale(f: dict[str, Any], scanned: str) -> dict[str, Any]:
    name = _table(f)
    return model.make(
        rule="OE-XRAY-STALE", category="storage_layout", action="eliminate",
        title=f["title"], artifacts=[_lakehouse(f, "reads")],
        current=f"{name} in {f.get('lakehouse_name')} hasn't been written for {f.get('days')} days.",
        problem="Either a load that should keep it fresh has stopped, or nothing uses it and it's stored for nothing.",
        evidence=_evidence(f, scanned, days=f.get("days")),
        recommendation="Find out who reads the table. Fix the load if it should still change; retire the table if "
                       "nothing needs it.",
        alternatives=["Keep it as it is if it's reference data that doesn't change, and record why."],
        effort="medium", risk="medium", confidence="low",
        validation=["Check lineage and recent queries for anything that still reads the table.",
                    "Before retiring it, keep a copy or a shortcut until its readers are confirmed."],
        rollback="Restore the table from the copy kept before retiring it.",
        source="X-ray bridge (OE-022)", next_step=_open(f), affects=[], impact=NO_CLAIM,
        key=[f"{f['lakehouse_id']}/{name}"])


def _empty(f: dict[str, Any], scanned: str) -> dict[str, Any]:
    return model.make(
        rule="OE-XRAY-EMPTY", category="storage_layout", action="eliminate",
        title=f["title"], artifacts=[_lakehouse(f, "remove")],
        current=f"{f.get('lakehouse_name')} has no tables and no files.",
        problem="An empty lakehouse adds an item to the workspace that nothing uses.",
        evidence=_evidence(f, scanned),
        recommendation="Delete the lakehouse if nothing will use it.",
        alternatives=["Keep it if a load is about to start writing to it."],
        effort="low", risk="low", confidence="medium",
        validation=["Check no pipeline, notebook or shortcut points at the lakehouse."],
        rollback="Create the lakehouse again; it held nothing.",
        source="X-ray bridge (OE-022)", next_step=_open(f), affects=[], impact=NO_CLAIM)


def _staging(f: dict[str, Any], scanned: str) -> dict[str, Any]:
    return model.make(
        rule="OE-XRAY-STAGING", category="storage_layout", action="eliminate",
        title=f["title"], artifacts=[_lakehouse(f, "remove")],
        current=f"{f.get('lakehouse_name')} is an older Dataflow Gen2 staging lakehouse; {f.get('kept')} is the "
                "newer one that's kept.",
        problem="Data staged in it is still stored, and dataflows stage in the newer one.",
        evidence=_evidence(f, scanned, kept=f.get("kept"), created=f.get("created")),
        recommendation="Remove it with X-ray > Remove staging, which first checks nothing has been written to it "
                       "for 30 days.",
        alternatives=["Keep it if a dataflow still stages there."],
        effort="low", risk="low", confidence="medium",
        validation=["X-ray's remove checks for recent writes before it deletes anything."],
        rollback="A removed staging lakehouse can't be restored; dataflows stage in the kept one.",
        source="X-ray bridge (OE-022)", next_step=_open(f), affects=[], impact=NO_CLAIM)


_ONE = {"small_files": _small_files, "vacuum": _vacuum, "stale": _stale, "empty": _empty, "staging": _staging}
