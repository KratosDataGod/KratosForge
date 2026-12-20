"""Readiness evidence for release management (WR-912): what each capability has, and what it still needs.

Two kinds of input, kept apart:

- Recorded evidence: ``readiness_evidence`` on a catalog feature, one note per criterion, written by release
  management in a reviewed PR. Only recorded evidence counts. ``catalog.validate`` refuses a sellable class
  (Commercially Ready, Enterprise Ready) unless all fifteen criteria have it.
- Signals: hints read from the evidence-based feature inventory (tests, docs, limitations, verification) and
  from the catalog itself (status, platforms, value). A signal points release management at where evidence
  may already exist. It never counts as evidence and never changes a readiness class.

Read-only and pure: nothing here gates, blocks or changes what anyone can use. Without the inventory (an
installed app has no docs folder) signals are unknown (None), never "missing".
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .catalog import Catalog, Feature

INVENTORY_PATH = Path(__file__).resolve().parents[3] / "docs" / "product" / "FEATURE_INVENTORY.json"
_BUILT = {"Implemented", "Partially Implemented", "Implemented but Not Exposed"}


def load_inventory(path: Path = INVENTORY_PATH) -> dict[str, dict[str, Any]] | None:
    """The inventory rows by FEAT id, or None when the file isn't there (an installed app, not the repo)."""
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))["features"]
    except FileNotFoundError:
        return None
    return {row["id"]: row for row in rows}


def _rows(feature: Feature, inventory: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return [inventory[ref] for ref in feature.inventory if ref in inventory]


def signals(feature: Feature, inventory: dict[str, dict[str, Any]] | None) -> dict[str, str | None]:
    """A short hint per criterion where the catalog or inventory suggests evidence may exist; None otherwise."""
    out: dict[str, str | None] = {}
    if feature.status == "implemented":
        out["functional_completeness"] = "catalog status implemented"
    if feature.platforms:
        out["platform_compatibility"] = "platforms: " + ", ".join(feature.platforms)
    if feature.value:
        out["customer_value"] = "value statement in catalog"
    if feature.docs:
        out["documentation"] = "catalog docs: " + ", ".join(feature.docs)
    if inventory is None:
        return out
    rows = _rows(feature, inventory)
    tests = sorted({t for row in rows for t in row.get("tests") or ()})
    docs = sorted({d for row in rows for d in row.get("docs") or ()})
    limits = sum(len(row.get("limitations") or ()) for row in rows)
    verified = sorted({row["verification"] for row in rows if row.get("verification") not in (None, "Unverified")})
    if tests:
        out["automated_tests"] = f"{len(tests)} test file(s) in the inventory"
    if docs and "documentation" not in out:
        out["documentation"] = "inventory docs: " + ", ".join(docs[:3]) + (" ..." if len(docs) > 3 else "")
    if limits:
        out["known_limitations"] = f"{limits} limitation(s) listed in the inventory"
    if verified:
        out["reliability"] = "inventory verification: " + ", ".join(verified)
    return out


def assess(feature: Feature, catalog: Catalog, inventory: dict[str, dict[str, Any]] | None) -> dict[str, Any]:
    """One capability: recorded evidence and signals per criterion, and what is still missing."""
    hints = signals(feature, inventory)
    criteria = {name: {"recorded": feature.readiness_evidence.get(name) or None, "signal": hints.get(name)}
                for name in catalog.readiness_criteria}
    missing = [name for name, c in criteria.items() if not c["recorded"]]
    classes = {r["id"]: r for r in catalog.readiness_classes}
    rows = _rows(feature, inventory) if inventory is not None else None
    return {
        "feature": feature.id, "name": feature.name, "family": feature.family, "owner": feature.owner,
        "status": feature.status, "readiness": feature.readiness,
        "sellable": bool(classes.get(feature.readiness, {}).get("sellable")),
        "recorded": len(criteria) - len(missing), "signals": sum(1 for c in criteria.values() if c["signal"]),
        "missing": missing, "criteria": criteria,
        # True when every mapped inventory row is built; None when there are no rows or no inventory.
        "inventory_built": None if not rows else all(row["status"] in _BUILT for row in rows),
    }


def report(catalog: Catalog, inventory: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """Every capability's assessment plus a summary for release management."""
    items = [assess(f, catalog, inventory) for f in catalog.features]
    total = len(catalog.readiness_criteria)
    built = [item for item in items if item["status"] != "planned"]
    gaps: Counter[str] = Counter(name for item in built for name in item["missing"])
    hinted: Counter[str] = Counter(name for item in built for name in item["missing"] if item["criteria"][name]["signal"])
    return {
        "catalog_version": catalog.version, "criteria": list(catalog.readiness_criteria),
        "inventory": inventory is not None,
        "summary": {
            "features": len(items),
            "by_readiness": dict(Counter(item["readiness"] for item in items)),
            "sellable": sum(1 for item in items if item["sellable"]),
            "fully_evidenced": [item["feature"] for item in items if item["recorded"] == total],
            # Built capabilities lacking recorded evidence for each criterion, most common gap first.
            # ``with_signal``: of those, how many have a signal pointing at where evidence may already exist.
            "gaps_in_built": [{"criterion": name, "features": n, "with_signal": hinted[name]}
                              for name, n in gaps.most_common()],
        },
        "features": items,
    }


def text(rep: dict[str, Any], feature_id: str | None = None) -> str:
    """A plain-text view of ``report`` for the command line."""
    total = len(rep["criteria"])
    if feature_id is not None:
        item = next((i for i in rep["features"] if i["feature"] == feature_id), None)
        if item is None:
            return f"Unknown capability {feature_id!r}."
        lines = [f"{item['feature']} ({item['readiness']}, {item['status']}): {item['recorded']}/{total} recorded"]
        for name, c in item["criteria"].items():
            mark = "recorded: " + c["recorded"] if c["recorded"] else ("signal: " + c["signal"] if c["signal"] else "-")
            lines.append(f"  {name}: {mark}")
        return "\n".join(lines)
    s = rep["summary"]
    lines = [f"Readiness for catalog {rep['catalog_version']}: {s['features']} capabilities, {s['sellable']} sellable.",
             "By class: " + ", ".join(f"{k} {v}" for k, v in sorted(s["by_readiness"].items())),
             f"Fully evidenced ({total}/{total}): " + (", ".join(s["fully_evidenced"]) or "none")]
    if not rep["inventory"]:
        lines.append("Inventory not found: signals from the inventory are unknown.")
    lines.append("Built capabilities missing recorded evidence, by criterion (with a signal to start from):")
    lines += [f"  {g['criterion']}: {g['features']} ({g['with_signal']})" for g in s["gaps_in_built"]]
    lines.append("capability | class | recorded | signals")
    lines += [f"{i['feature']} | {i['readiness']} | {i['recorded']}/{total} | {i['signals']}" for i in rep["features"]]
    return "\n".join(lines)
