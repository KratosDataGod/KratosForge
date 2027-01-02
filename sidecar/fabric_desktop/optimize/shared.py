"""Reading and writing Optimize's shared tables, safely with many installations at once.

Every row gets a ``record_id`` worked out from what it records, so writing the same thing twice
(a retry, a second sync, two PCs that found the same problem) adds one row. Writes go in batches
of at most ``BATCH`` rows, one insert-only MERGE commit each, retried with backoff after a lost
commit race. Nothing here updates or deletes a row.

- **Findings.** A problem has a ``fingerprint`` (rule, artifact, target), the same on every PC.
  Each observation is a row; reading them back gives one finding per fingerprint, with when it
  was first and last seen and by how many runs.
- **Runs.** An analysis run's row is written last. Readers count only findings from runs that
  have a row, so a run that failed part way shows nothing until it is recorded again with the
  same run id, which writes only the rows still missing.
- **Recommendations.** One per fingerprint and kind, opened once whoever sees it first. Its state
  changes are events; the latest event wins (each change is stamped later than the state it
  changed), ties broken by record id so every PC agrees.
- **Workspaces.** Reads take the workspaces the person can open and leave out everything about
  items elsewhere. This keeps the app from showing what the person couldn't see in Fabric; it is
  not a security boundary, because anyone who can read the lakehouse can read every row.
- **Overhead.** ``rows_sent`` and ``commits`` count what this object wrote, so a sync can record
  its own cost (``record_measurements``) as Measured figures for this PC.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from typing import Any, Iterable

import polars as pl

from .. import redact
from ..measurement import ESTIMATED, MEASURED, UNKNOWN
from . import schema, setup
from .installation import Installation

BATCH = 5000

OPEN, ACCEPTED, APPLIED, DISMISSED, VERIFIED, SUPERSEDED = (
    "open", "accepted", "applied", "dismissed", "verified", "superseded")
# Which state a recommendation may move to from each state. "open" again means it came back
# (dismissed by mistake, or a fix that didn't hold).
TRANSITIONS: dict[str | None, set[str]] = {
    None: {OPEN},
    OPEN: {ACCEPTED, APPLIED, DISMISSED, SUPERSEDED},
    ACCEPTED: {OPEN, APPLIED, DISMISSED, SUPERSEDED},
    APPLIED: {OPEN, VERIFIED, SUPERSEDED},
    DISMISSED: {OPEN, SUPERSEDED},
    VERIFIED: {OPEN, SUPERSEDED},
    SUPERSEDED: set(),
}
SEVERITIES = ("high", "medium", "low", "info")


def record_id(*parts: Any) -> str:
    """A stable id for a row: the same parts give the same id on every PC."""
    return hashlib.sha256("\x1f".join("" if p is None else str(p) for p in parts).encode()).hexdigest()[:32]


def artifact_key(workspace_id: str, item_id: str) -> str:
    """How Optimize names a Fabric item: by its ids, never its display name (names change and repeat)."""
    if not (workspace_id or "").strip() or not (item_id or "").strip():
        raise ValueError("A Fabric item needs its workspace id and item id; a display name isn't enough.")
    return f"{workspace_id.strip()}/{item_id.strip()}"


def workspace_of(key: str) -> str:
    return key.split("/", 1)[0]


def fingerprint(rule_id: str, key: str, target: str = "") -> str:
    """The same problem on the same artifact has the same fingerprint, whoever finds it."""
    if not (rule_id or "").strip():
        raise ValueError("A finding needs the id of the rule that found it.")
    return record_id("finding", rule_id, key, target or "")


def timestamp(value: Any = None) -> str:
    """A time as these tables store it: UTC, ISO 8601 to the microsecond, so times from every PC
    compare correctly as text. None means now."""
    if value is None:
        at = dt.datetime.now(dt.timezone.utc)
    else:
        at = value if isinstance(value, dt.datetime) else dt.datetime.fromisoformat(str(value))
        if at.tzinfo is None:
            raise ValueError(f"A time needs its time zone: {value}")
    return at.astimezone(dt.timezone.utc).isoformat(timespec="microseconds")


def _after(previous: str | None) -> str:
    """Now, and always later than ``previous``: a change made on a PC whose clock is behind still
    sorts after the state the person saw when they made it."""
    at = dt.datetime.now(dt.timezone.utc)
    if previous:
        before = dt.datetime.fromisoformat(previous)
        if at <= before:
            at = before + dt.timedelta(microseconds=1)
    return timestamp(at)


def _clean(text: Any) -> Any:
    """Free text as everyone who reads the lakehouse will see it: anything credential-shaped removed."""
    return redact.secrets(text) if isinstance(text, str) and text else text


def recommendation_id(fp: str, kind: str) -> str:
    return record_id("recommendation", fp, kind)


class Shared:
    """The active optimization lakehouse, as this installation reads and writes it.

    ``access`` is what connecting found ("write", "read" or "none"). Writes are refused when it
    isn't "write", and when another installation has since upgraded the lakehouse to a schema
    this app doesn't know.
    """

    def __init__(self, lake: Any, installation: Installation, access: str = "write", batch: int = BATCH):
        self.lake = lake
        self.installation = installation
        self.access = access
        self.batch = max(1, int(batch))
        self.rows_sent = 0  # rows handed to an insert, including ones already there
        self.commits = 0
        self.version: int | None = None  # the schema version the lakehouse is at, found by _check_writable

    # Writing

    def _check_writable(self) -> None:
        if self.access != "write":
            raise PermissionError("This lakehouse is open read-only for you, so Optimize can't add results to it. "
                                  "To add them, ask for Contributor on its workspace.")
        version = max(setup.applied_versions(self.lake), default=0)
        if version > schema.latest():
            raise setup.SchemaMismatch(setup.NEWER)
        # An older lakehouse is written with its own version's columns until someone upgrades it.
        self.version = version or None

    def _write(self, name: str, rows: list[dict[str, Any]]) -> int:
        """Insert ``rows`` in batches; returns how many rows were sent. A batch that fails after its
        retries stops the write and raises: the batches before it stay, and writing the same rows
        again adds only the ones still missing."""
        # The MERGE skips rows already in the table, not repeats within what it is given.
        rows = list({r["record_id"]: r for r in reversed(rows)}.values())[::-1]
        for i in range(0, len(rows), self.batch):
            setup.write(self.lake, self.installation, name, rows[i:i + self.batch], self.version)
            self.commits += 1
            self.rows_sent += len(rows[i:i + self.batch])
        return len(rows)

    def record_analysis(self, run: dict[str, Any], artifacts: Iterable[dict[str, Any]] = (),
                        findings: Iterable[dict[str, Any]] = (),
                        recommendations: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
        """Record one analysis run: the artifacts it looked at, what it found and what it recommends.

        ``run`` has ``run_id`` (unique per run on this PC), ``started_at``, ``status``, ``scope`` and
        ``rule_set_version``. Artifacts and findings name items by ``workspace_id`` and ``item_id``.
        A finding has ``rule_id`` and optionally ``target`` (a column, a file, a step), ``severity``,
        ``title``, ``detail`` and ``evidence``. A recommendation names its finding the same way (or
        by ``fingerprint``) and has a ``kind`` plus optional ``reason``, ``impact``, ``effort`` and
        ``confidence``. Recording the same run again adds only what is missing.
        """
        self._check_writable()
        run_id = str(run.get("run_id") or "").strip()
        if not run_id:
            raise ValueError("An analysis run needs a run_id.")
        run_key = record_id("run", self.installation.id, run_id)
        observed = timestamp(run.get("finished_at"))
        arts = []
        for a in artifacts:
            key = artifact_key(a.get("workspace_id", ""), a.get("item_id", ""))
            arts.append({"record_id": record_id("artifact", key, run_key), "artifact_key": key,
                         "workspace_id": workspace_of(key), "item_id": key.split("/", 1)[1],
                         "item_type": a.get("item_type"), "display_name": a.get("display_name"),
                         "run_id": run_key, "observed_at": observed})
        found = []
        for f in findings:
            key = artifact_key(f.get("workspace_id", ""), f.get("item_id", ""))
            fp = fingerprint(f.get("rule_id", ""), key, f.get("target", ""))
            severity = (f.get("severity") or "info").lower()
            if severity not in SEVERITIES:
                raise ValueError(f"Severity must be one of {', '.join(SEVERITIES)}, not {severity}.")
            found.append({"record_id": record_id("observation", fp, run_key), "fingerprint": fp,
                          "rule_id": f["rule_id"], "rule_version": f.get("rule_version"), "artifact_key": key,
                          "target": f.get("target") or "", "severity": severity, "title": _clean(f.get("title")),
                          "detail": _clean(f.get("detail")), "evidence": _clean(f.get("evidence")), "run_id": run_key,
                          "observed_at": observed})
        fps = {r["fingerprint"] for r in found}
        recs = []
        for r in recommendations:
            fp = r.get("fingerprint") or fingerprint(
                r.get("rule_id", ""), artifact_key(r.get("workspace_id", ""), r.get("item_id", "")), r.get("target", ""))
            if fp not in fps:
                raise ValueError("A recommendation must be for a finding recorded in the same run.")
            kind = (r.get("kind") or "").strip()
            if not kind:
                raise ValueError("A recommendation needs a kind.")
            rid = recommendation_id(fp, kind)
            # One "opened" event per recommendation, whichever PC sees it first; seeing it again,
            # even after it was dismissed, adds nothing.
            recs.append({"record_id": record_id("recommendation-opened", rid), "recommendation_id": rid,
                         "fingerprint": fp, "kind": kind, "state": OPEN, "reason": _clean(r.get("reason")),
                         "impact": _clean(r.get("impact")), "effort": r.get("effort"), "confidence": r.get("confidence"),
                         "at": observed})
        self._write("artifacts", arts)
        self._write("findings", found)
        self._write("recommendations", recs)
        # Last, so readers never count a run whose rows aren't all there.
        self._write("analysis_runs", [{
            "record_id": run_key, "run_id": run_key,
            "started_at": timestamp(run["started_at"]) if run.get("started_at") else None, "finished_at": observed,
            "status": run.get("status") or "complete", "scope": run.get("scope"),
            "rule_set_version": run.get("rule_set_version"), "artifacts_scanned": len(arts), "findings": len(found),
            "error": run.get("error")}])
        return {"run_id": run_key, "artifacts": len(arts), "findings": len(found), "recommendations": len(recs)}

    def record_local_executions(self, rows: Iterable[dict[str, Any]]) -> int:
        """Add runs on this PC (optimize/local_runs.py rows); each ``execution_id`` is added once,
        however often the same runs are shared again. Returns how many rows were sent."""
        self._check_writable()
        rows = [r | {"record_id": r["execution_id"]} for r in rows]
        return self._write("local_execution", rows) if rows else 0

    def record_measurements(self, measurements: Iterable[dict[str, Any]]) -> int:
        """Add measurements (measurement.py's shape, already validated); each id is added once."""
        self._check_writable()
        rows = [{"record_id": m["id"], "measurement_id": m["id"], "classification": m["classification"],
                 "metric": m["metric"], "unit": m["unit"], "value": m["value"], "currency": m.get("currency"),
                 "workload_key": m.get("workload_id"), "run_id": m.get("run_id"), "workspace_id": m.get("workspace_id"),
                 "capacity_id": m.get("capacity_id"), "source": m.get("source"), "method": m.get("method") or None,
                 "collected_at": m.get("collected_at"), "period_start": (m.get("period") or {}).get("start"),
                 "period_end": (m.get("period") or {}).get("end"),
                 "assumptions": json.dumps(m["assumptions"]) if m.get("assumptions") else None,
                 "uncertainty": m.get("uncertainty"), "reason": m.get("reason") or None} for m in measurements]
        return self._write("measurements", rows) if rows else 0

    def local_execution_ids(self) -> set[str]:
        """This installation's runs already in the lakehouse."""
        df = self.rows("local_execution")
        if not len(df):
            return set()
        return set(df.filter(pl.col("installation_id") == self.installation.id)["execution_id"].to_list())

    def set_recommendation_state(self, recommendation_id_: str, state: str, reason: str = "",
                                 workspaces: Iterable[str] | None = None) -> dict[str, Any]:
        """Move a recommendation to ``state`` (accepted, applied, dismissed, verified, superseded, or
        open again), as a new event. Refused when the move isn't allowed from its current state."""
        self._check_writable()
        current = next((r for r in self.recommendations(workspaces, include_closed=True)
                        if r["recommendation_id"] == recommendation_id_), None)
        if current is None:
            raise ValueError("That recommendation isn't in this lakehouse, or is for an item you can't open.")
        if current["state"] not in TRANSITIONS:  # a state a newer version added, such as "reversed"
            # the state is read from the shared lakehouse, so anyone's row: shown short and on one line
            raise ValueError(f"A newer version of KratosForge marked this recommendation "
                             f"{redact.one_line(current['state'], 40)}. "
                             "Update KratosForge to change it here.")
        if state not in TRANSITIONS[current["state"]]:
            raise ValueError(f"A recommendation that is {current['state']} can't be marked {state}.")
        at = _after(current["changed_at"])
        # Everyone who reads the lakehouse sees the reason, so anything credential-shaped is removed first.
        event = {"record_id": record_id("recommendation-state", recommendation_id_, state, at, self.installation.id),
                 "recommendation_id": recommendation_id_, "fingerprint": current["fingerprint"],
                 "kind": current["kind"], "state": state, "reason": redact.secrets(reason or "")[:500] or None,
                 "impact": current["impact"],
                 "effort": current["effort"], "confidence": current["confidence"], "at": at}
        self._write("recommendations", [event])
        self._write("audit", [{"record_id": record_id("audit", event["record_id"]), "at": at,
                               "action": "recommendation_state", "target": recommendation_id_, "outcome": state,
                               "message": f"from {current['state']}"}])
        return {**current, "state": state, "state_reason": event["reason"], "previous_state": current["state"],
                "changed_at": at, "changed_by": self.installation.id}

    # Reading

    def rows(self, name: str) -> pl.DataFrame:
        """Every row of ``fdopt_<name>``, each record once (defensively: the MERGE already dedups)."""
        cols = schema.expected()[schema.table(name)]
        try:
            df = self.lake.rows(schema.table(name))
        except Exception as exc:
            if "not found" in str(exc).lower() or "TableNotFound" in type(exc).__name__:
                df = None
            else:
                raise
        if df is None:
            return pl.DataFrame(schema=cols)
        return df.unique(subset=[schema.KEY], keep="first", maintain_order=True)

    def _finished_runs(self) -> set[str]:
        return set(self.rows("analysis_runs")["run_id"].drop_nulls().to_list())

    @staticmethod
    def _visible(df: pl.DataFrame, column: str, workspaces: Iterable[str] | None) -> pl.DataFrame:
        if workspaces is None:
            return df
        allowed = list({w for w in workspaces if w})
        return df.filter(pl.col(column).str.split("/").list.first().is_in(allowed))

    def _observations(self, workspaces: Iterable[str] | None) -> pl.DataFrame:
        """Finding rows from recorded runs, for items in ``workspaces``."""
        df = self.rows("findings")
        df = df.filter(pl.col("run_id").is_in(list(self._finished_runs())))
        return self._visible(df, "artifact_key", workspaces)

    def findings(self, workspaces: Iterable[str] | None = None) -> list[dict[str, Any]]:
        """One row per problem: its latest observation, when it was first and last seen, in how many
        runs and by how many installations. Only items in ``workspaces`` (None: all)."""
        df = self._observations(workspaces)
        if not len(df):
            return []
        df = df.sort(["observed_at", "record_id"])
        out = df.group_by("fingerprint", maintain_order=True).agg(
            pl.col("rule_id", "rule_version", "artifact_key", "target", "severity", "title", "detail",
                   "evidence").last(),
            pl.col("observed_at").min().alias("first_seen"),
            pl.col("observed_at").max().alias("last_seen"),
            pl.col("run_id").n_unique().alias("occurrences"),
            pl.col("installation_id").n_unique().alias("installations"),
        )
        rank = {s: i for i, s in enumerate(SEVERITIES)}
        rows = sorted(out.to_dicts(), key=lambda r: r["last_seen"] or "", reverse=True)
        return sorted(rows, key=lambda r: rank.get(r["severity"], len(rank)))  # most severe, then most recent

    def recommendations(self, workspaces: Iterable[str] | None = None,
                        include_closed: bool = False) -> list[dict[str, Any]]:
        """Each recommendation at its latest state, with its finding's artifact: ``reason``, ``impact``,
        ``effort`` and ``confidence`` are from when it was opened, ``state_reason`` is what the last
        change said. Dismissed, verified and superseded ones, and states a newer version added, only with
        ``include_closed``."""
        events = self.rows("recommendations")
        if not len(events):
            return []
        where = self._observations(workspaces).select("fingerprint", "artifact_key").unique(subset=["fingerprint"])
        events = events.join(where, on="fingerprint", how="inner")
        if not len(events):
            return []
        events = events.sort(["at", "record_id"])
        opened = events.group_by("recommendation_id", maintain_order=True).agg(
            pl.col("reason", "impact", "effort", "confidence").first(), pl.col("at").min().alias("opened_at"))
        latest = events.group_by("recommendation_id", maintain_order=True).agg(
            pl.col("fingerprint", "kind", "state", "artifact_key").last(),
            pl.col("reason").last().alias("state_reason"),
            pl.col("at").last().alias("changed_at"),
            pl.col("installation_id").last().alias("changed_by"),
            pl.len().alias("events"),
        ).join(opened, on="recommendation_id", how="left")
        latest = latest.with_columns(pl.when(pl.col("events") > 1).then(pl.col("state_reason")).alias("state_reason"))
        if not include_closed:
            # Only the states known to be still open: one a newer version added (such as "retired") isn't
            # offered as something to act on here.
            latest = latest.filter(pl.col("state").is_in([OPEN, ACCEPTED, APPLIED]))
        return latest.sort(["changed_at", "recommendation_id"], descending=[True, False]).to_dicts()

    # The Overview dashboard (OPT-005)

    def dashboard(self, workspaces: Iterable[str] | None = None, days: int = 30,
                  now_: dt.datetime | None = None) -> dict[str, Any]:
        """Overview's figures, read from the shared tables for items in ``workspaces``:
        ``work`` (open findings by rule, fixes and dismissals in the last ``days`` days by kind, and
        the installations that recorded an analysis then) and ``savings`` grouped by classification.
        Groups are never added together, and within a group each unit keeps its own total. A savings
        row is shown only when its workspace is one the person can open (a row with no workspace
        can't be checked, so it isn't shown). Potential counts open recommendations and Unknown counts
        fixes with no savings row: neither is a saving."""
        now_ = now_ or dt.datetime.now(dt.timezone.utc)
        since = (now_ - dt.timedelta(days=days)).isoformat()
        findings = self.findings(workspaces)
        recs = self.recommendations(workspaces, include_closed=True)
        closed = {r["fingerprint"] for r in recs if r["state"] not in (OPEN, ACCEPTED)}
        open_findings = [f for f in findings if f["fingerprint"] not in closed]
        recent = [r for r in recs if (r.get("changed_at") or "") >= since]
        fixed = [r for r in recent if r["state"] in (APPLIED, VERIFIED)]
        dismissed = [r for r in recent if r["state"] == DISMISSED]
        runs = self.rows("analysis_runs")
        runs = runs.filter(pl.col("finished_at").fill_null("") >= since) if len(runs) else runs
        work = {"days": days, "open_findings": len(open_findings), "open_by_rule": _counts(f["rule_id"] for f in open_findings),
                "fixed": len(fixed), "fixed_by_kind": _counts(r["kind"] for r in fixed), "dismissed": len(dismissed),
                "installations": runs["installation_id"].drop_nulls().n_unique() if len(runs) else 0,
                "last_analysis": runs["finished_at"].drop_nulls().max() if len(runs) else None}
        return {"work": work, "savings": self._savings_groups(workspaces, recs)}

    def _savings_groups(self, workspaces: Iterable[str] | None, recs: list[dict[str, Any]]) -> dict[str, Any]:
        df = self.rows("savings")
        if workspaces is not None:
            allowed = list({w for w in workspaces if w})
            df = df.filter(pl.col("workspace_id").is_in(allowed)) if "workspace_id" in df.columns else df.clear()
        rows = df.sort(["period_end", schema.KEY], descending=[True, False], nulls_last=True).to_dicts() if len(df) else []
        # The ledger is append-only: a correction or reversal names the row it corrects and carries no
        # figure of its own here, so the row it corrects no longer stands and neither is shown as a figure.
        corrected = {str(r["corrects"]) for r in rows if r.get("corrects")}
        groups: dict[str, Any] = {cls: {"rows": 0, "totals": [], "evidence": [],
                                        "left_out": {"corrected": 0, "older": 0}} for cls in (MEASURED, ESTIMATED)}
        totals: dict[str, dict[str, float]] = {MEASURED: {}, ESTIMATED: {}}
        latest: set[tuple[Any, ...]] = set()
        for r in rows:
            if r.get("corrects") or r.get("event_type") in ("correction", "reversal"):
                continue
            if r.get("value") is None or not r.get("unit"):
                continue  # a row without a figure or a unit can't be shown as one
            cls = _shown_class(r)
            if cls is None:
                continue
            g = groups[cls]
            if {str(r.get(k)) for k in (schema.KEY, "savings_id") if r.get(k)} & corrected:
                g["left_out"]["corrected"] += 1
                continue
            # The same workload measured again for a later period replaces the earlier figure rather
            # than adding to it (rows are newest first).
            same = (r.get("workload_key"), r.get("counts_for"), r.get("metric"), r["unit"])
            if r.get("workload_key") and r.get("metric"):
                if same in latest:
                    g["left_out"]["older"] += 1
                    continue
                latest.add(same)
            if str(r["unit"]).lower() not in NOT_ADDED_UNITS:  # a percentage is shown on its row, never added up
                totals[cls][r["unit"]] = totals[cls].get(r["unit"], 0.0) + float(r["value"])
            g["evidence"].append({k: r.get(k) for k in (
                "savings_id", "workload_key", "category", "metric", "unit", "value", "method", "confidence",
                "assumptions", "baseline_runs", "compared_runs", "period_start", "period_end")}
                | {"stored_as": r.get("classification")})
        for cls in (MEASURED, ESTIMATED):
            groups[cls]["rows"] = len(groups[cls]["evidence"])
            groups[cls]["totals"] = [{"unit": u, "value": round(v, 6)} for u, v in sorted(totals[cls].items())]
        with_savings = set(df["recommendation_id"].drop_nulls().to_list()) if len(df) else set()
        groups["potential"] = {"recommendations": sum(r["state"] in (OPEN, ACCEPTED) for r in recs)}
        groups[UNKNOWN] = {"fixes": sum(r["state"] in (APPLIED, VERIFIED) and r["recommendation_id"] not in with_savings
                                        for r in recs)}
        return groups


# Units whose rows are shown one by one and never added into a total.
NOT_ADDED_UNITS = frozenset({"percent", "%", "ratio", "pct"})


def _shown_class(r: dict[str, Any]) -> str | None:
    """The group a savings row is shown in. A row stored as measured shows as Measured only when its
    evidence is there (baseline and compared runs); without it, the writer's label isn't enough and it
    shows as Estimated."""
    cls = r.get("classification")
    if cls == MEASURED:
        return MEASURED if (r.get("baseline_runs") or 0) > 0 and (r.get("compared_runs") or 0) > 0 else ESTIMATED
    return ESTIMATED if cls == ESTIMATED else None


def _counts(values: Iterable[Any]) -> list[dict[str, Any]]:
    """How many of each value, most first, then by name."""
    out: dict[str, int] = {}
    for v in values:
        out[str(v or "other")] = out.get(str(v or "other"), 0) + 1
    return [{"name": k, "count": n} for k, n in sorted(out.items(), key=lambda kv: (-kv[1], kv[0]))]
