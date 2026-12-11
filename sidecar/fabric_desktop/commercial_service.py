"""Settings > Editions (WR-905, Preview): the engine calls behind My KratosForge, View as and Compare.

Read-only. Nothing is written, nothing is sent, and no call grants or removes access:

    commercial_status    mode, catalog version, this PC's licence state (none until licences exist),
                         counts of included capabilities, and the View as targets
    commercial_view_as   what one edition or plan includes (works in every mode; grants nothing)
    commercial_compare   what one edition adds over another
    commercial_matrix    every capability against every edition, for the product owner: Development
                         Mode only (an environment variable, not a security boundary: the catalog it
                         shows ships in every build and holds nothing secret)
"""

from __future__ import annotations

from typing import Any

from .commercial import catalog as cat
from .commercial import entitlements as ent

METHODS = {"commercial_status", "commercial_view_as", "commercial_compare", "commercial_matrix"}


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 64:
        raise ValueError(f"{name} must be an edition or plan id")
    return value


class CommercialMixin:
    def _entitlements(self) -> ent.Entitlements:
        # No licence source exists yet (Phase 3, WR-913): every PC reads as Community.
        return ent.Entitlements(cat.load(), None)

    def commercial_status(self) -> dict[str, Any]:
        service = self._entitlements()
        return {**service.status(), "view_targets": ent.view_targets(service.catalog),
                "families": [{"id": f["id"], "name": f["name"]} for f in service.catalog.families],
                "membership_attributes": list(service.catalog.membership_attributes)}

    def commercial_view_as(self, target: str) -> dict[str, Any]:
        return ent.view_as(cat.load(), _text(target, "target"))

    def commercial_compare(self, current: str, other: str) -> dict[str, Any]:
        return cat.load().compare(_text(current, "current"), _text(other, "other"))

    def commercial_matrix(self) -> dict[str, Any]:
        if self._entitlements().mode != "development":
            raise PermissionError("The edition matrix is for the product owner's development builds only")
        return cat.load().matrix()
