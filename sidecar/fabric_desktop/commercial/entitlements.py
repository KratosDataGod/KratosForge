"""The one entitlement interface (WR-902): may this person use this capability here, and why?

Every feature-access decision in the app goes through ``Entitlements.check``. Nothing else compares
edition names. Five questions are kept apart, and only the third is this module's own:

    1. authentication   who the person is: auth.py, untouched here
    2. authorization    what Fabric, Databricks or Snowflake lets them reach: always the platform's own
                        permissions. A KratosForge licence never grants any
    3. entitlement      whether their edition (or a feature entitlement) includes the capability
    4. availability     whether the capability is built (catalog status)
    5. compatibility    whether the platform they picked supports it (catalog platforms)

Operating modes (catalog operating_mode):

    community_preview  the default. ``allowed`` is true for every built capability, whatever the
                       licence says; ``entitled`` and ``included_in`` only report what an edition
                       would include. Nobody loses anything.
    development        the same, plus ``simulate`` to try any edition, licence state or expiry. It
                       comes only from the FABRIC_DESKTOP_COMMERCIAL_DEV environment variable, never
                       from settings or policy, and Commercial Mode ignores it.
    commercial         refused unless the catalog records the product owner's approval. Even then,
                       always_available capabilities (the person's own work, security, support) are
                       never gated, and an expired licence never deletes or locks anything.

Pure: no disk, no network.
"""

from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass
from typing import Any, Mapping

from . import catalog as cat
from . import licence as lic

DEV_ENV = "FABRIC_DESKTOP_COMMERCIAL_DEV"


class CommercialModeNotApproved(RuntimeError):
    """Commercial Mode was asked for without the product owner's recorded approval."""


@dataclass(frozen=True)
class Decision:
    feature: str
    allowed: bool          # may the person use it now (the only field the app acts on)
    entitled: bool         # does the edition, a feature entitlement or always_available include it
    available: bool        # is it built
    compatible: bool       # does the chosen platform support it (True when no platform was given)
    mode: str
    edition: str
    included_in: tuple[str, ...]
    code: str              # ok, preview_not_included, not_entitled, not_built, not_on_platform, unknown
    reason: str
    trial_days: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"feature": self.feature, "allowed": self.allowed, "entitled": self.entitled,
                "available": self.available, "compatible": self.compatible, "mode": self.mode,
                "edition": self.edition, "included_in": list(self.included_in), "code": self.code,
                "reason": self.reason, "trial_days": self.trial_days}


def resolve_mode(catalog: cat.Catalog, environ: Mapping[str, str] | None = None) -> str:
    """The mode this engine runs in. Commercial needs approval; development needs the environment variable."""
    environ = os.environ if environ is None else environ
    if catalog.mode == "commercial":
        if cat.approval_problems(catalog.commercial_mode_approval):
            raise CommercialModeNotApproved("Commercial Mode needs the product owner's approval")
        return "commercial"
    if environ.get(DEV_ENV) == "1":
        return "development"
    return "community_preview"


VIEW_AS_NOTE = "A preview of what this edition includes. It changes nothing you can use."


def view_as(catalog: cat.Catalog, target: str) -> dict[str, Any]:
    """What an edition or a plan includes, for the always-available "View as" switcher (Chris, 2026-12-11).

    It works in every mode, Commercial included, and never grants anything: it reads the catalog only, and
    no Decision or licence comes from it. ``target`` is an edition id or a plan id (a plan shows its
    edition's capabilities, plus its own attributes such as Founding Forger).
    """
    plan = catalog.plan(target)
    edition_id = plan["edition"] if plan else target
    edition = catalog.edition(edition_id)
    if edition is None:
        raise KeyError(f"No edition or plan {target!r}")
    rows = [{"id": f.id, "name": f.name, "family": f.family, "value": f.value, "status": f.status,
             "readiness": f.readiness, "included": edition_id in f.editions or f.always_available,
             "trial_days": f.trial_days} for f in catalog.features]
    built = [r for r in rows if r["status"] != "planned"]
    return {"target": target, "edition": edition, "plan": plan, "grants_access": False, "note": VIEW_AS_NOTE,
            "attributes": list((plan or {}).get("grants_attributes", [])),
            "counts": {"included": sum(1 for r in built if r["included"]),
                       "not_included": sum(1 for r in built if not r["included"]),
                       "planned": sum(1 for r in rows if r["status"] == "planned" and r["included"])},
            "features": rows}


def view_targets(catalog: cat.Catalog) -> list[dict[str, Any]]:
    """Every edition and plan the switcher offers, editions first, in catalog order."""
    editions = [{"id": e["id"], "name": e["name"], "kind": "edition"}
                for e in sorted(catalog.editions, key=lambda e: e["order"])]
    plans = [{"id": p["id"], "name": p["name"], "kind": p["kind"], "edition": p["edition"]} for p in catalog.plans]
    return editions + plans


class Entitlements:
    def __init__(self, catalog: cat.Catalog | None = None, licence: lic.Licence | None = None, *,
                 mode: str | None = None, now: dt.datetime | None = None,
                 environ: Mapping[str, str] | None = None) -> None:
        self.catalog = catalog or cat.load()
        self.licence = licence
        self.mode = mode or resolve_mode(self.catalog, environ)
        if self.mode not in cat.MODES:
            raise ValueError(f"Unknown mode {self.mode!r}")
        if self.mode == "commercial" and cat.approval_problems(self.catalog.commercial_mode_approval):
            raise CommercialModeNotApproved("Commercial Mode needs the product owner's approval")
        self.now = now or dt.datetime.now(dt.timezone.utc)

    @property
    def edition(self) -> str:
        return lic.effective_edition(self.licence, self.now)

    def simulate(self, edition: str | None = None, licence: lic.Licence | None = None,
                 now: dt.datetime | None = None) -> "Entitlements":
        """The same decisions for another edition, licence or moment. Development Mode only."""
        if self.mode != "development":
            raise PermissionError("Edition simulation is only for Development Mode")
        if edition is not None and self.catalog.edition(edition) is None:
            raise KeyError(f"No edition {edition!r}")
        if licence is None and edition is not None:
            licence = None if edition == "community" else lic.Licence(edition=edition)
        return Entitlements(self.catalog, licence if (licence or edition) else self.licence,
                            mode="development", now=now or self.now)

    def check(self, feature_id: str, platform: str | None = None) -> Decision:
        feature = self.catalog.feature(feature_id)
        edition = self.edition
        if feature is None:
            # Unknown ids are allowed in preview so a missing registry row can never break existing work,
            # and refused in Commercial Mode so a typo can't open a paid capability.
            allowed = self.mode != "commercial"
            return Decision(feature_id, allowed, False, False, True, self.mode, edition, (), "unknown",
                            "This capability isn't in the KratosForge feature registry.")
        licensed = feature.always_available or edition in feature.editions or (
            self.licence is not None and feature_id in self.licence.features
            and lic.state(self.licence, self.now) in ("active", "trial", "grace"))
        available = feature.implemented
        compatible = platform is None or platform in feature.platforms
        included = tuple(e for e in self.catalog.edition_ids() if e in feature.editions)
        if not available:
            code, reason = "not_built", f"{feature.name} isn't built yet."
        elif not compatible:
            code, reason = "not_on_platform", f"{feature.name} doesn't run on {platform}."
        elif licensed:
            code, reason = "ok", ""
        elif self.mode == "commercial":
            code, reason = "not_entitled", f"{feature.name} is part of {self._names(included)}."
        else:
            code = "preview_not_included"
            reason = (f"Included while KratosForge is in Community Preview. Proposed for {self._names(included)}."
                      if included else "Included while KratosForge is in Community Preview.")
        allowed = available and compatible and (licensed or self.mode != "commercial")
        return Decision(feature_id, allowed, licensed, available, compatible, self.mode, edition, included,
                        code, reason, feature.trial_days)

    def allowed(self, feature_id: str, platform: str | None = None) -> bool:
        return self.check(feature_id, platform).allowed

    def status(self) -> dict[str, Any]:
        """Mode, edition and licence state, with counts of what the edition includes."""
        counts = {"included": 0, "preview_access": 0, "not_built": 0}
        for feature in self.catalog.features:
            decision = self.check(feature.id)
            key = "not_built" if not decision.available else "included" if decision.entitled else "preview_access"
            counts[key] += 1
        return {"mode": self.mode, "catalog_version": self.catalog.version,
                "licence": lic.summary(self.licence, self.now), "features": counts}

    def _names(self, edition_ids: tuple[str, ...]) -> str:
        names = [str((self.catalog.edition(e) or {}).get("name", e)) for e in edition_ids]
        if not names:
            return "no edition"
        if len(names) == 1:
            return names[0]
        return ", ".join(names[:-1]) + " and " + names[-1]
