"""The commercial catalog: product families, editions, plans and the feature registry (WR-900).

catalog.json is data. Packaging (which edition includes which capability, prices, seats, trials) changes
there and never in code. A product family says what a capability does; an edition says what a customer
is entitled to use; the two are kept apart.

Every price in the catalog is a hypothesis (price.status "hypothesis") until the product owner approves
it. ``validate`` refuses any other price status, and any sellable readiness class (Commercially Ready,
Enterprise Ready) without evidence for every readiness criterion.

Pure: reads catalog.json (or a dict given to it) and nothing else.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

CATALOG_PATH = Path(__file__).with_name("catalog.json")
FEATURE_ID = re.compile(r"^(platform|academy|professional|enterprise|marketplace|partner)(\.[a-z0-9_]+){2,3}$")
INVENTORY_ID = re.compile(r"^FEAT-[A-Z]{2,4}-[0-9]{2}$")
STATUSES = ("implemented", "partial", "planned")
MODES = ("development", "community_preview", "commercial")
PLATFORMS = ("local", "fabric", "databricks", "snowflake")
# Price statuses validate accepts. "approved" is deliberately missing: approving a price is the product
# owner's decision, and adding it here is the change that records it.
PRICE_STATUSES = ("hypothesis",)
# What a recorded Commercial Mode approval must name: who approved, when (ISO date), and the decision's
# reference (a card or message id). A missing, empty or placeholder value refuses Commercial Mode.
APPROVAL_FIELDS = ("approved_by", "approved_at", "decision_ref")
_PLACEHOLDERS = {"", "tbd", "todo", "x", "n/a", "na", "none", "null", "?", "-", "pending", "test"}


def _iso_date(value: str) -> bool:
    try:
        dt.date.fromisoformat(value.strip()[:10])
    except ValueError:
        return False
    return True


def approval_problems(approval: Any) -> list[str]:
    """Why ``approval`` can't turn on Commercial Mode; an empty list when it names who, when and which decision."""
    if not isinstance(approval, dict):
        return ["Commercial Mode needs a recorded product owner approval (commercial_mode_approval)"]
    problems = []
    for name in APPROVAL_FIELDS:
        value = approval.get(name)
        if not isinstance(value, str) or value.strip().lower() in _PLACEHOLDERS:
            problems.append(f"commercial_mode_approval.{name} must name a real value")
    when = approval.get("approved_at")
    if isinstance(when, str) and when.strip().lower() not in _PLACEHOLDERS and not _iso_date(when):
        problems.append("commercial_mode_approval.approved_at must be an ISO date")
    return problems


class CatalogError(ValueError):
    """catalog.json breaks a rule; the message lists every problem found."""


@dataclass(frozen=True)
class Feature:
    id: str
    name: str
    description: str
    family: str
    category: str
    platforms: tuple[str, ...]
    status: str
    readiness: str
    editions: tuple[str, ...]
    always_available: bool
    inventory: tuple[str, ...]
    source: tuple[str, ...]
    depends_on: tuple[str, ...]
    owner: str
    value: str
    docs: tuple[str, ...]
    trial_days: int | None = None
    usage_limits: dict[str, Any] | None = None
    readiness_evidence: dict[str, str] = field(default_factory=dict)
    # Where a concept capability is meant to go once it is built. A concept is never in an edition: no
    # edition may offer something that doesn't exist yet.
    planned_editions: tuple[str, ...] = ()

    @property
    def implemented(self) -> bool:
        """Built and reachable now (fully or partly), as opposed to planned."""
        return self.status in ("implemented", "partial")

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "description": self.description, "family": self.family,
                "category": self.category, "platforms": list(self.platforms), "status": self.status,
                "readiness": self.readiness, "editions": list(self.editions), "planned_editions": list(self.planned_editions),
                "always_available": self.always_available, "inventory": list(self.inventory),
                "depends_on": list(self.depends_on), "owner": self.owner, "value": self.value,
                "docs": list(self.docs), "trial_days": self.trial_days}


@dataclass(frozen=True)
class Catalog:
    version: str
    mode: str
    commercial_mode_approval: dict[str, Any] | None
    families: tuple[dict[str, Any], ...]
    editions: tuple[dict[str, Any], ...]
    plans: tuple[dict[str, Any], ...]
    readiness_classes: tuple[dict[str, Any], ...]
    readiness_criteria: tuple[str, ...]
    membership_attributes: tuple[dict[str, Any], ...]
    features: tuple[Feature, ...]
    licence_kinds: tuple[str, ...] = ()

    def feature(self, feature_id: str) -> Feature | None:
        return self._by_id().get(feature_id)

    def edition(self, edition_id: str) -> dict[str, Any] | None:
        return next((e for e in self.editions if e["id"] == edition_id), None)

    def plan(self, plan_id: str) -> dict[str, Any] | None:
        return next((p for p in self.plans if p["id"] == plan_id), None)

    def edition_ids(self) -> list[str]:
        return [e["id"] for e in sorted(self.editions, key=lambda e: e["order"])]

    def _by_id(self) -> dict[str, Feature]:
        return {f.id: f for f in self.features}

    def matrix(self) -> dict[str, Any]:
        """Every feature against every edition, for the product owner's matrix (acceptance 9)."""
        editions = self.edition_ids()
        rows: list[dict[str, Any]] = [
            {"feature": f.id, "name": f.name, "family": f.family, "status": f.status, "readiness": f.readiness,
             "always_available": f.always_available, "included": {e: (e in f.editions) for e in editions},
             "planned_editions": list(f.planned_editions)}
            for f in self.features]
        totals = {e: sum(1 for f in self.features if e in f.editions) for e in editions}
        return {"catalog_version": self.version, "editions": editions, "rows": rows, "totals": totals}

    def compare(self, current: str, other: str) -> dict[str, Any]:
        """What ``other`` adds over ``current`` and what it lacks, grouped by family (acceptance 8)."""
        for edition_id in (current, other):
            if self.edition(edition_id) is None:
                raise KeyError(f"No edition {edition_id!r}")
        added = [f for f in self.features if other in f.editions and current not in f.editions]
        lost = [f for f in self.features if current in f.editions and other not in f.editions]
        both = [f for f in self.features if current in f.editions and other in f.editions]
        # Concepts meant for ``other`` but not ``current``: shown apart, never as something the edition adds.
        planned = [f for f in self.features if other in f.planned_editions and current not in f.planned_editions]

        def grouped(items: list[Feature]) -> dict[str, list[dict[str, Any]]]:
            out: dict[str, list[dict[str, Any]]] = {}
            for f in items:
                out.setdefault(f.family, []).append({"id": f.id, "name": f.name, "value": f.value,
                                                     "status": f.status, "readiness": f.readiness})
            return out

        return {"current": self.edition(current), "other": self.edition(other), "adds": grouped(added),
                "lacks": grouped(lost), "shared": len(both),
                "planned": [{"id": f.id, "name": f.name} for f in planned]}


def _feature(row: dict[str, Any]) -> Feature:
    return Feature(id=row["id"], name=row["name"], description=row.get("description") or row["name"],
                   family=row["family"], category=row["category"], platforms=tuple(row.get("platforms", ())),
                   status=row["status"], readiness=row["readiness"], editions=tuple(row.get("editions", ())),
                   always_available=bool(row.get("always_available")), inventory=tuple(row.get("inventory", ())),
                   source=tuple(row.get("source", ())), depends_on=tuple(row.get("depends_on", ())),
                   owner=row.get("owner", ""), value=row.get("value", ""), docs=tuple(row.get("docs", ())),
                   trial_days=row.get("trial"), usage_limits=row.get("usage_limits"),
                   readiness_evidence=dict(row.get("readiness_evidence") or {}),
                   planned_editions=tuple(row.get("planned_editions", ())))


def validate(data: dict[str, Any]) -> list[str]:
    """Every rule catalog.json breaks, as plain sentences; an empty list when it is sound."""
    problems: list[str] = []
    families = {f["id"] for f in data.get("families", [])}
    editions = {e["id"] for e in data.get("editions", [])}
    readiness = {r["id"]: r for r in data.get("readiness_classes", [])}
    criteria = set(data.get("readiness_criteria", []))
    if data.get("operating_mode") not in MODES:
        problems.append(f"operating_mode must be one of {', '.join(MODES)}")
    if data.get("operating_mode") == "commercial":
        problems.extend(approval_problems(data.get("commercial_mode_approval")))
    for priced in [*data.get("editions", []), *data.get("plans", [])]:
        status = (priced.get("price") or {}).get("status")
        if status not in PRICE_STATUSES:
            problems.append(f"{priced.get('id')}: price status {status!r} is not allowed; prices stay hypotheses until approved")
    for plan in data.get("plans", []):
        if plan.get("edition") not in editions:
            problems.append(f"plan {plan.get('id')}: unknown edition {plan.get('edition')!r}")
    seen: set[str] = set()
    for row in data.get("features", []):
        fid = row.get("id", "?")
        if fid in seen:
            problems.append(f"{fid}: listed twice")
        seen.add(fid)
        if not FEATURE_ID.fullmatch(fid):
            problems.append(f"{fid}: id must look like family.area.capability")
        elif fid.split(".", 1)[0] != row.get("family"):
            problems.append(f"{fid}: id must start with its family {row.get('family')!r}")
        if row.get("family") not in families:
            problems.append(f"{fid}: unknown family {row.get('family')!r}")
        if row.get("status") not in STATUSES:
            problems.append(f"{fid}: status must be one of {', '.join(STATUSES)}")
        if row.get("readiness") not in readiness:
            problems.append(f"{fid}: unknown readiness {row.get('readiness')!r}")
        elif readiness[row["readiness"]].get("sellable"):
            evidence = row.get("readiness_evidence") or {}
            missing = sorted(criteria - {k for k, v in evidence.items() if v})
            if missing:
                problems.append(f"{fid}: {row['readiness']} needs evidence for {', '.join(missing)}")
        if row.get("status") == "planned" and row.get("readiness") not in ("concept", "experimental"):
            problems.append(f"{fid}: a planned capability can only be concept or experimental")
        if row.get("readiness") == "concept" and row.get("editions"):
            problems.append(f"{fid}: a concept capability can't be in an edition; list it under planned_editions")
        if row.get("planned_editions") and row.get("readiness") != "concept":
            problems.append(f"{fid}: only a concept capability has planned_editions; once built, list it under editions")
        for edition in [*row.get("editions", []), *row.get("planned_editions", [])]:
            if edition not in editions:
                problems.append(f"{fid}: unknown edition {edition!r}")
        if row.get("always_available") and set(row.get("editions", [])) != editions:
            problems.append(f"{fid}: always_available capabilities belong to every edition")
        for platform in row.get("platforms", []):
            if platform not in PLATFORMS:
                problems.append(f"{fid}: unknown platform {platform!r}")
        for ref in row.get("inventory", []):
            if not INVENTORY_ID.fullmatch(ref):
                problems.append(f"{fid}: inventory id {ref!r} is not a FEAT- id")
        if not row.get("inventory") and not row.get("source") and row.get("status") != "planned":
            problems.append(f"{fid}: a built capability needs inventory ids or source paths as evidence")
        if not row.get("owner"):
            problems.append(f"{fid}: needs an owning lane")
        trial = row.get("trial")
        if trial is not None and (not isinstance(trial, int) or not 1 <= trial <= 90):
            problems.append(f"{fid}: trial must be 1 to 90 days")
    for row in data.get("features", []):
        for dep in row.get("depends_on", []):
            if dep not in seen:
                problems.append(f"{row.get('id')}: depends on unknown {dep!r}")
    return problems


def from_dict(data: dict[str, Any]) -> Catalog:
    problems = validate(data)
    if problems:
        raise CatalogError("; ".join(problems))
    return Catalog(version=str(data["catalog_version"]), mode=data["operating_mode"],
                   commercial_mode_approval=data.get("commercial_mode_approval"),
                   families=tuple(data["families"]), editions=tuple(data["editions"]), plans=tuple(data["plans"]),
                   readiness_classes=tuple(data["readiness_classes"]),
                   readiness_criteria=tuple(data["readiness_criteria"]),
                   membership_attributes=tuple(data.get("membership_attributes", ())),
                   features=tuple(_feature(r) for r in data["features"]),
                   licence_kinds=tuple(data.get("licence_kinds", ())))


@lru_cache(maxsize=1)
def load() -> Catalog:
    """The catalog the build ships with."""
    return from_dict(json.loads(CATALOG_PATH.read_text(encoding="utf-8")))
