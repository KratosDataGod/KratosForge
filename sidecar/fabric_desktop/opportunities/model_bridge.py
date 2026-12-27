"""Best practices check findings about a semantic model's performance as opportunities (OE-023).

The check (model_bpa) runs Microsoft's semantic-link-labs rules in Fabric and its findings are kept on
this PC, one file per model. This module reshapes the last check of each model in the assessed
workspaces: its Error and Warning findings in the Performance category, one opportunity per model. A
semantic model isn't a scheduled workload the engine measures, so nothing is claimed or counted: how
much faster the model refreshes or answers after a fix isn't measured.
"""

from __future__ import annotations

from typing import Any

from . import model

SOURCE = "Best practices check of the semantic model (semantic-link-labs, run in Fabric)"
NO_CLAIM = {"basis": "model", "note": ("No run time or capacity is claimed: how much faster the model refreshes "
                                       "and answers queries after the fix isn't measured.")}
SEVERITIES = ("Error", "Warning")
SHOWN = 10  # findings listed per model; the rest are counted


def from_bpa(records: list[Any] | None) -> list[dict[str, Any]]:
    """One opportunity per model whose last check found Performance rules at Error or Warning."""
    out = []
    for r in records or []:
        if not isinstance(r, dict) or not r.get("model_id") or not isinstance(r.get("findings"), list):
            continue
        found = [f for f in r["findings"] if isinstance(f, dict) and f.get("category") == "Performance"
                 and f.get("severity") in SEVERITIES]
        if found:
            out.append(_model(r, found))
    return out


def _model(r: dict[str, Any], found: list[dict[str, Any]]) -> dict[str, Any]:
    name = str(r.get("model") or "the model")
    when = f" on {r['checked_at']}" if r.get("checked_at") else ""
    errors = sum(1 for f in found if f.get("severity") == "Error")
    ev = [model.evidence("bpa_performance", f"{f.get('severity')}: {f.get('rule')} ({f.get('object_type')} "
                         f"{f.get('object')}). {f.get('description') or ''}".strip(), SOURCE + when,
                         rule=f.get("rule"), severity=f.get("severity"), object=f.get("object"), url=f.get("url") or None)
          for f in found[:SHOWN]]
    if len(found) > SHOWN:
        left = len(found) - SHOWN
        ev.append(model.evidence("more_findings", ("1 more finding wasn't listed" if left == 1 else
                                                   f"{left} more findings weren't listed")
                                 + f", because only the first {SHOWN} are.", SOURCE + when, left=left))
    item = {"workspace_id": r.get("workspace_id"), "item_id": r["model_id"], "type": "SemanticModel", "name": name}
    many = len(found) > 1
    return model.make(
        rule="OE-MODEL-PERF", category="inefficient_code", action="optimize_in_place",
        title=f"{name} has {len(found)} performance finding{'s' if many else ''} from its best practices check",
        artifacts=[item | {"role": "change"}],
        current=(f"The last best practices check of {name} found {len(found)} performance rule"
                 f"{'s' if many else ''} broken at Error or Warning"
                 + (f", {errors} of them at Error." if errors else ".")),
        problem="The model refreshes, stores or answers queries less efficiently than it could.",
        evidence=ev,
        recommendation="Fix each finding the evidence lists, as its rule describes, starting with the Errors.",
        alternatives=["Leave a finding as it is where the model needs it that way, and record why."],
        effort="low" if not many else "medium", risk="low", confidence="high",
        validation=["Check the reports on the model still show the same numbers after each change.",
                    "Compare the model's refresh time and a report's query time before and after."],
        rollback="Put the previous version of the model back (from Git or a deployment pipeline).",
        source="model check bridge (OE-023)",
        next_step={"kind": "inspect", "label": "Open the semantic model", "items": [item]},
        affects=[], impact=NO_CLAIM, key=[r["model_id"]])
