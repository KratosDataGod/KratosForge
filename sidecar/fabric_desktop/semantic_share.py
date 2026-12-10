"""Semantic findings for the shared Optimize lakehouse (OSSIE-009a, engine only): metric conflicts, duplicate
measures and duplicate tables across semantic models.

``analysis_rows(models, checked_at=...)`` reads every model's definition as the metric registry does (a
``model.bim`` (TMSL), a TMDL folder's files, an Ossie document, or a Fabric Semantic View named with ``kind``) and
returns the input of ``optimize.shared.Shared.record_analysis``: one run, every model as an item, and one finding
and one recommendation per model a problem touches. It reads only what it is given and writes nothing; the
Optimize lakehouse owns the writer and its consent step.

Three rules:

- ``semantic.metric-conflict``: one metric name, two or more expressions that don't agree
  (``metric_registry.conflicts``). High when a governed definition is among them, else medium.
- ``semantic.duplicate-measure``: one expression under two or more names, in one model or across models. Inferred:
  a shared form is a hint, not a decision. Low.
- ``semantic.duplicate-table``: one table name with the same column names in two or more models. Inferred. Low.

The fingerprint is the rule, the model and the target (the metric name, the names sharing an expression, or the
table), so a finding someone dismissed stays dismissed when it's found again. The run id is a hash of the models'
ids, the time and the metric keys, so recording the same check twice adds nothing.

Nothing here estimates a saving: impact is ``{"basis": "not estimated"}``. The evidence holds no expression text:
an expression is its length and keyed fingerprint, as in the metric registry, and conflict evidence is L2's change
lines (functions, tables and columns, with literals withheld). Free text goes through ``redact``.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from collections.abc import Iterable, Mapping
from typing import Any

from . import metric_registry as mr, redact

RULE_SET_VERSION = "semantic-1"
RULE_CONFLICT = "semantic.metric-conflict"
RULE_DUPLICATE_MEASURE = "semantic.duplicate-measure"
RULE_DUPLICATE_TABLE = "semantic.duplicate-table"
MAX_MODELS = 200  # one run's models; more is a ValueError, not a slow run
_NOT_ESTIMATED = {"basis": "not estimated"}


def _json(value: Any) -> str:
    return json.dumps(redact.walk(value, stringify=True), sort_keys=True, separators=(",", ":"), default=str)


def _text(value: Any) -> str:
    return redact.secrets(str(value or ""))


def _labels(models: list[Mapping[str, Any]]) -> list[str]:
    """One source label per model, unique ignoring case: its display name, with its workspace and item ids added
    when another model already has that label (a display name can look like another's label with an id)."""
    names = [mr._cut(str(m.get("display_name") or m.get("item_id") or "").strip() or "model") for m in models]
    repeated = {n.casefold() for n in names if sum(o.casefold() == n.casefold() for o in names) > 1}
    taken: set[str] = set()
    out = []
    for n, m in zip(names, models, strict=True):
        label = n if n.casefold() not in repeated else f"{n} [{m['item_id']}]"
        if label.casefold() in taken:
            label = f"{n} [{m['workspace_id']}/{m['item_id']}]"
        i = 2
        base = label
        while label.casefold() in taken:  # still taken: number it, so no model is ever dropped
            label, i = f"{base} ({i})", i + 1
        taken.add(label.casefold())
        out.append(label)
    return out


def _checked(models: Iterable[Mapping[str, Any]], checked_at: str) -> list[Mapping[str, Any]]:
    try:
        zoned = dt.datetime.fromisoformat(str(checked_at)).tzinfo is not None
    except ValueError:
        zoned = False
    if not zoned:
        raise ValueError("The check needs a finish time with its time zone before it can be shared.")
    out = list(models)
    if not out:
        raise ValueError("There are no semantic models to check.")
    if len(out) > MAX_MODELS:
        raise ValueError(f"One check can share at most {MAX_MODELS} models, not {len(out)}. Check fewer at a time.")
    seen: set[tuple[str, str]] = set()
    for m in out:
        ws, item = str(m.get("workspace_id") or "").strip(), str(m.get("item_id") or "").strip()
        if not ws or not item:
            raise ValueError(f"{_text(m.get('display_name')) or 'A model'} has no workspace or id, so it can't be "
                             "shared. Read the model again.")
        if (ws, item) in seen:
            raise ValueError(f"{_text(m.get('display_name')) or 'A model'} is listed twice. List each model once.")
        seen.add((ws, item))
    return out


def _tables(label: str, definition: Any, kind: str | None) -> dict[str, tuple[str, frozenset[str]]]:
    """Folded table name -> (shown name, folded column names) for one definition."""
    side, _ = mr._read(label, definition, kind)
    cols: dict[str, tuple[str, set[str]]] = {}
    for e in side.entries:
        if e["kind"] == "column":
            _, table, column = e["key"]
            cols.setdefault(str(table).strip().casefold(), (str(table), set()))[1].add(str(column).strip().casefold())
    return {k: (shown, frozenset(c)) for k, (shown, c) in cols.items() if c}


def _metric_evidence(r: dict[str, Any]) -> dict[str, Any]:
    return {"model": r["source"], "table": r["table"], "name": r["name"], "basis": r["basis"],
            "expression_chars": r["expression_chars"], "expression_fingerprint": r["expression_fingerprint"],
            "governance": r["governance"]}


def run_id(models: list[Mapping[str, Any]], checked_at: str, rows: list[dict[str, Any]]) -> str:
    """The same models (in any order) checked at the same instant (in any zone) with the same metric keys."""
    instant = dt.datetime.fromisoformat(str(checked_at)).astimezone(dt.timezone.utc).isoformat()
    raw = json.dumps([sorted([str(m["workspace_id"]), str(m["item_id"])] for m in models), instant,
                      sorted(str(r["key"]) for r in rows)], separators=(",", ":"))
    return "sem-" + hashlib.sha256(raw.encode()).hexdigest()[:16]


def analysis_rows(models: Iterable[Mapping[str, Any]], *, checked_at: str,
                  governed: Iterable[tuple[str, str, str | None, str]] = (),
                  unread: Iterable[str] = ()) -> dict[str, Any]:
    """``record_analysis``'s arguments (run, artifacts, findings, recommendations) for one check of ``models``.

    Each model has ``workspace_id``, ``item_id``, ``display_name``, ``definition`` and, for a Semantic View, ``kind``.
    ``governed`` holds the (workspace_id, item_id, table, name) of governed metrics; every other metric is local. A model that
    can't be read is a ValueError naming it. ``unread`` names models the caller couldn't read: the run is then
    partial, and they are named in its scope."""
    models = _checked(models, checked_at)
    labels = _labels(models)
    by_label = dict(zip(labels, models, strict=True))
    definitions = {lb: m.get("definition") for lb, m in by_label.items()}
    kinds = {lb: str(m["kind"]) for lb, m in by_label.items() if m.get("kind")}
    label_of = {(str(m["workspace_id"]), str(m["item_id"])): lb for lb, m in by_label.items()}
    governed_rows = [(label_of[(str(w), str(i))], t, str(n)) for w, i, t, n in governed if (str(w), str(i)) in label_of]
    rows = mr.metrics(definitions, kinds=kinds, governed=governed_rows)
    missing = [_text(mr._cut(u)) for u in unread]

    run = {"run_id": run_id(models, checked_at, rows), "started_at": checked_at, "finished_at": checked_at,
           "status": "partial" if missing else "complete", "rule_set_version": RULE_SET_VERSION,
           "scope": _json({"models": labels, "metrics": len(rows)} | ({"unread": missing} if missing else {}))}
    artifacts = [{"workspace_id": str(m["workspace_id"]), "item_id": str(m["item_id"]), "item_type": "SemanticModel",
                  "display_name": _text(m.get("display_name"))} for m in models]
    findings: list[dict[str, Any]] = []
    recommendations: list[dict[str, Any]] = []
    recorded: set[tuple[str, str, str, str]] = set()

    def add(label: str, rule: str, target: str, severity: str, title: str, detail: str, evidence: Any,
            kind: str, reason: str, confidence: str) -> None:
        m = by_label[label]
        where = {"workspace_id": str(m["workspace_id"]), "item_id": str(m["item_id"]), "rule_id": rule,
                 "target": _text(target)}
        seen = (where["workspace_id"], where["item_id"], rule, where["target"])
        if seen in recorded:
            return  # one finding per rule, model and target, as the fingerprint is
        recorded.add(seen)
        findings.append(where | {"rule_version": RULE_SET_VERSION, "severity": severity, "title": _text(title),
                                 "detail": _text(detail), "evidence": _json(evidence)})
        recommendations.append(where | {"kind": kind, "reason": _text(reason), "impact": _json(_NOT_ESTIMATED),
                                        "effort": None, "confidence": confidence})  # effort not measured

    # Metric conflicts: one name, expressions that don't agree.
    by_name: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_name.setdefault(mr._name(r), []).append(r)
    for group in by_name.values():
        found = mr.conflicts(group)["conflicts"]
        if not found:
            continue
        c = found[0]
        governed_hit = bool(c["governed"])
        for label in dict.fromkeys(r["source"] for r in group):
            others = len(c["agree"]) - 1
            add(label, RULE_CONFLICT, c["name"], "high" if governed_hit else "medium",
                f"Metric {c['name']} has {len(c['agree'])} different definitions",
                f"{c['name']} is defined in {len(c['sources'])} places and they don't agree"
                f" ({others} other version{'s' if others != 1 else ''})."
                + (" A governed definition is among them." if governed_hit else ""),
                {"metrics": [_metric_evidence(r) for r in group], "agree": c["agree"], "changes": c["evidence"]},
                "consolidate",
                "Agree one definition for this metric and use it in every model"
                + (", starting from the governed one." if governed_hit else "."),
                "high")

    # Duplicate measures: one expression under several names.
    by_key: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r["basis"] != mr.NO_EXPRESSION:
            by_key.setdefault(r["key"], []).append(r)
    for group in by_key.values():
        names = list(dict.fromkeys(mr._name(r) for r in group))
        if len(names) < 2:
            continue
        shown = sorted(dict.fromkeys(mr._cut(r["name"]) for r in group), key=str.casefold)
        target = mr._cut(", ".join(shown))
        for label in dict.fromkeys(r["source"] for r in group):
            add(label, RULE_DUPLICATE_MEASURE, target, "low",
                f"{len(names)} measures share one expression ({mr.INFERRED})",
                f"{', '.join(shown)} have the same {'L2 form' if group[0]['basis'] == mr.L2 else 'text'}. "
                "This is inferred: check whether they mean the same thing before you merge them.",
                {"basis": group[0]["basis"], "inferred": True, "metrics": [_metric_evidence(r) for r in group]},
                "consolidate", "If they mean the same thing, keep one measure and point reports at it.",
                "medium" if group[0]["basis"] == mr.L2 else "low")

    # Duplicate tables: one table name with the same column names in several models.
    tables: dict[tuple[str, frozenset[str]], list[tuple[str, str]]] = {}
    for lb in labels:
        for folded, (shown_name, cols) in _tables(lb, definitions[lb], kinds.get(lb)).items():
            tables.setdefault((folded, cols), []).append((lb, shown_name))
    for (_, cols), where in tables.items():
        if len(where) < 2:
            continue
        name = mr._cut(where[0][1])
        for lb, _shown in where:
            add(lb, RULE_DUPLICATE_TABLE, name, "low",
                f"Table {name} is in {len(where)} models ({mr.INFERRED})",
                f"{name} has the same {len(cols)} column names in {len(where)} models. This is inferred from names "
                "only: check that they load the same data before you share one copy.",
                {"inferred": True, "columns": len(cols), "models": [w for w, _ in where]},
                "consolidate",
                "If they load the same data, keep one copy in a shared model or one lakehouse table and "
                "point the other models at it.", "low")

    return {"run": run, "artifacts": artifacts, "findings": findings, "recommendations": recommendations}
