"""Estate X-ray findings as opportunities (OE-022), so one assessment lists them beside the workload
analyzers without scanning OneLake again.

X-ray reads each Delta table's log (xray.py); this module only reshapes a finished scan's findings.
A lakehouse isn't a scheduled workload, so these opportunities claim no run time or CU (``affects``
is empty and nothing is counted in the totals): what compaction or a vacuum is worth isn't measured.
Access and cost findings aren't optimization opportunities here (one names people, the other is an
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
    return out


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
