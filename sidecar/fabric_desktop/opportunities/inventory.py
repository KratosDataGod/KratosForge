"""The workloads in a workspace, from what Fabric already says about them (OE-001).

Pure: the service reads Fabric (items, definitions, job history) and hands the results here, so
the same code runs on a live read and on the demonstration fixture. Nothing is executed: notebook
code is kept as text for the analyzers to parse, and a pipeline definition is read with the
pipeline reader the Pipelines page uses.

A workload::

    {"workspace_id", "workspace_name", "capacity_id", "item_id", "type", "name",
     "definition": "read" | "not_read" | "unsupported", "problem": str | None,
     "cells": [source, ...]            (notebooks)
     "default_lakehouse": id | None    (notebooks)
     "activities": [{...}]             (pipelines: name, type, inactive, type_properties)
     "runs": {...}                     (see :func:`run_summary`)}
"""

from __future__ import annotations

import datetime as dt
import json
import re
import statistics
from typing import Any

from .. import b64
from ..notebook_formats import parse_source
from ..orchestration.definition import DefinitionError, loads
from ..timeutil import parse_time

ANALYZED = {"Notebook", "DataPipeline"}
_PY_CELL = re.compile(r"^# (?:CELL|MARKDOWN|PARAMETERS CELL) \*+\s*$", re.MULTILINE)
_PY_META = re.compile(r"^# META(?:DATA \*+[ \t]*| .*)?$\n?", re.MULTILINE)
_PY_DEFAULT_LH = re.compile(r'"default_lakehouse"\s*:\s*"([^"]+)"')


def _when(text: Any) -> dt.datetime | None:
    return parse_time(text) if isinstance(text, str) else None


def _span_end(job: dict[str, Any], start: dt.datetime) -> dt.datetime | None:
    """A run's end for its span: None (still running) only when Fabric says it's in progress. A run
    that ended without an end time (failed, cancelled, deduped, never started) takes no time."""
    end = _when(job.get("endTimeUtc"))
    if end is not None:
        return end
    return None if str(job.get("status") or "").lower() in RUNNING else start


RUNNING = ("inprogress", "running")
SPANS_MAX = 2000  # scheduled runs kept with their times per item; past this, who started a run isn't worked out


def run_summary(jobs: list[dict[str, Any]] | None, now: dt.datetime, days: int) -> dict[str, Any]:
    """What the item's Fabric job history says about the last ``days`` days.

    ``seconds`` are measured from Fabric's start and end times of finished runs. ``scheduled`` counts
    runs Fabric started on a schedule. ``None`` history means it couldn't be read, which is not the
    same as no runs."""
    if jobs is None:
        return {"read": False, "days": days, "runs": None, "scheduled": None, "failed": None,
                "seconds_total": None, "seconds_median": None, "first": None, "last": None, "scheduled_spans": None}
    since = now - dt.timedelta(days=days)
    kept: list[tuple[dict[str, Any], dt.datetime]] = []
    for j in jobs:
        t = _when(j.get("startTimeUtc"))
        if t is not None and since <= t <= now:
            kept.append((j, t))
    secs = []
    for j, start in kept:
        end = _when(j.get("endTimeUtc"))
        if end is not None and end >= start and j.get("status") in ("Completed", "Failed", "Cancelled"):
            secs.append((end - start).total_seconds())
    starts = sorted(t for _, t in kept)
    sched = sorted(((t, _span_end(j, t)) for j, t in kept
                    if str(j.get("invokeType") or "").lower() == "scheduled"), key=lambda r: r[0])
    return {"read": True, "days": days, "runs": len(kept),
            "scheduled": sum(1 for j, _ in kept if str(j.get("invokeType") or "").lower() == "scheduled"),
            "failed": sum(1 for j, _ in kept if j.get("status") == "Failed"),
            "seconds_total": round(sum(secs), 3) if secs else (0.0 if not kept else None),
            "seconds_median": round(statistics.median(secs), 3) if secs else None,
            "timed_runs": len(secs),
            "first": starts[0].isoformat(timespec="seconds") if starts else None,
            "last": starts[-1].isoformat(timespec="seconds") if starts else None,
            # start and end of each scheduled run, to tell whose schedule started a run; None past SPANS_MAX
            "scheduled_spans": [[a.isoformat(timespec="seconds"), b.isoformat(timespec="seconds") if b else None]
                                for a, b in sched] if len(sched) <= SPANS_MAX else None}


def _parts(definition: dict[str, Any]) -> list[dict[str, Any]]:
    inner = definition.get("definition") if isinstance(definition, dict) else None
    inner = inner if isinstance(inner, dict) else definition
    parts = inner.get("parts") if isinstance(inner, dict) else None
    return [p for p in parts if isinstance(p, dict)] if isinstance(parts, list) else []


def _decode(part: dict[str, Any]) -> str:
    payload = part.get("payload")
    if part.get("payloadType", "InlineBase64") != "InlineBase64":
        return str(payload or "")
    try:  # read short or as empty, a notebook would look like it runs less than it does
        if not isinstance(payload, str):
            raise ValueError("no payload")
        return b64.decode_exact(payload).decode("utf-8", "replace")
    except ValueError:
        raise ValueError("the notebook's content was left out because Fabric didn't send it as whole base64. Open "
                         "the notebook in Fabric to check it still loads.") from None


def notebook_content(definition: dict[str, Any]) -> tuple[list[str], str | None]:
    """A notebook definition's code cells (sources, in order) and its default lakehouse id.

    Reads the ipynb form (asked for with ?format=ipynb) and, failing that, Fabric's .py, .sql or .scala form.
    Markdown cells are left out: they don't run. Raises ValueError when there's no content."""
    part = next((p for p in _parts(definition) if str(p.get("path", "")).startswith("notebook-content")), None)
    if part is None:
        raise ValueError("the definition has no notebook-content part")
    text = _decode(part)
    if str(part.get("path")).endswith(".ipynb"):
        try:
            doc = json.loads(text)
        except RecursionError:
            raise ValueError("the notebook is nested too deep to be a notebook") from None
        if not isinstance(doc, dict) or not isinstance(doc.get("cells") or [], list):
            raise ValueError("the notebook has no cells list")
        lh = doc.get("metadata")
        for key in ("dependencies", "lakehouse", "default_lakehouse"):
            lh = lh.get(key) if isinstance(lh, dict) else None
        cells = []
        for c in doc.get("cells") or []:
            if not isinstance(c, dict):
                raise ValueError("a cell in the notebook isn't an object")
            if c.get("cell_type") != "code":
                continue
            src = c.get("source")
            cells.append("".join(src) if isinstance(src, list) else str(src or ""))
        return cells, lh if isinstance(lh, str) and lh else None
    found = _PY_DEFAULT_LH.search(text)
    if str(part.get("path")).endswith((".sql", ".scala")):
        parsed = parse_source(text, str(part.get("path")))
        if parsed["format"] != "Fabric notebook source":
            raise ValueError(f"{str(part.get('path'))[:80]} doesn't start with Fabric's notebook source header")
        return [c["source"] for c in parsed["cells"] if c["type"] == "code"], found.group(1) if found else None
    if not str(part.get("path")).endswith(".py"):
        raise ValueError(f"{str(part.get('path'))[:80]} isn't a notebook format this reads (.ipynb, .py, .sql or .scala)")
    chunks = _PY_CELL.split(text)
    markers = _PY_CELL.findall(text)
    cells = [_PY_META.sub("", chunk).strip("\n") for marker, chunk in zip(markers, chunks[1:], strict=False)
             if "MARKDOWN" not in marker]
    return cells, found.group(1) if found else None


def pipeline_activities(definition: dict[str, Any], name: str) -> list[dict[str, Any]]:
    """Every activity of a pipeline (nested ones too), with what the analyzers need."""
    imported = loads(json.dumps(definition), name_hint=name)
    return [{"name": a.name, "type": a.type, "inactive": a.inactive, "type_properties": a.type_properties,
             "path": a.path, "container": a.container, "policy": _policy(a.raw.get("policy")),
             "depends_on": [{"activity": d.activity, "conditions": list(d.conditions)} for d in a.depends_on]}
            for a in imported.pipeline.all_activities()]


# Why a definition wasn't read when nothing failed: the read budget ran out, or the item was past the read cap.
LIMITS = ("budget", "cap")
POLICY_KEYS = ("retry", "retryIntervalInSeconds", "timeout", "secureInput", "secureOutput")


def _policy(policy: Any) -> dict[str, Any]:
    """An activity's retry, timeout and secure input/output settings, as the definition states them
    (absent keys stay absent: Fabric's defaults aren't filled in, so a reader can tell "not set")."""
    return {k: policy[k] for k in POLICY_KEYS if k in policy} if isinstance(policy, dict) else {}


def workloads(workspace: dict[str, Any], items: list[dict[str, Any]], definitions: dict[str, dict[str, Any]],
              jobs: dict[str, list[dict[str, Any]] | None], *, now: dt.datetime, days: int) -> list[dict[str, Any]]:
    """The workspace's workloads. ``definitions`` maps item id to a getDefinition result, or to
    ``{"error": text}`` when it couldn't be read (with ``"limit"``: "budget" or "cap" when it wasn't read
    because of the assessment's own limits, not a failure); ``jobs`` maps item id to its job instances
    (``None`` when unread)."""
    out = []
    for it in items:
        item_id, kind = str(it.get("id") or ""), str(it.get("type") or "")
        if not item_id:
            continue
        w: dict[str, Any] = {"workspace_id": workspace.get("id"), "workspace_name": workspace.get("displayName") or "",
                             "capacity_id": workspace.get("capacityId"), "item_id": item_id, "type": kind,
                             "name": str(it.get("displayName") or ""), "definition": "unsupported", "problem": None,
                             "runs": run_summary(jobs.get(item_id), now, days)}
        if kind in ANALYZED:
            got = definitions.get(item_id)
            if got is None or "error" in got:
                w["definition"] = "not_read"
                w["problem"] = (got or {}).get("error") or "The definition wasn't read."
                limit = (got or {}).get("limit")
                if limit in LIMITS:
                    w["limit"] = limit
            else:
                try:
                    if kind == "Notebook":
                        w["cells"], w["default_lakehouse"] = notebook_content(got)
                    else:
                        w["activities"] = pipeline_activities(got, w["name"])
                    w["definition"] = "read"
                except (ValueError, DefinitionError, KeyError, TypeError) as exc:
                    w["definition"] = "not_read"
                    w["problem"] = f"The definition couldn't be read: {exc}"
        out.append(w)
    out.sort(key=lambda w: (w["type"], w["name"].lower(), w["item_id"]))
    return out
