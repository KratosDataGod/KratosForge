"""Settings > Editions (WR-905, Preview): the engine calls behind My KratosForge, View as, Compare and Licence.

The edition calls only read. Nothing is sent anywhere, and no call grants or removes access:

    commercial_status    mode, catalog version, this PC's licence state (none until licences exist),
                         counts of included capabilities, and the View as targets
    commercial_view_as   what one edition or plan includes (works in every mode; grants nothing)
    commercial_compare   what one edition adds over another
    commercial_matrix    every capability against every edition, for the product owner: Development
                         Mode only (an environment variable, not a security boundary: the catalog it
                         shows ships in every build and holds nothing secret)

Licence (WR-913, the screen Chris approved 2026-12-27). A licence document is verified on this PC
(commercial/licence_file.py) and kept only when it verifies, in <data>/licence/:

    commercial_licence_add     verify a licence document's text; keep it when it verifies
    commercial_licence_order   an order number: the licence service isn't set up yet, so this says so
                               (no network call is made)
    commercial_licence_check   verify the kept document again, on this PC
    commercial_licence_remove  forget the kept document (back to Community; no work is touched)

The latest signed time ever accepted (high_water) stays after a remove, so winding the clock back can't
revive an old document. No trusted issuer key ships yet, so in a customer build every document is
refused as not from KratosForge, and in Community Preview nothing is ever blocked.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

from . import jsonfile
from .commercial import catalog as cat
from .commercial import entitlements as ent
from .commercial import licence as lic
from .commercial import licence_file as lf

METHODS = {"commercial_status", "commercial_view_as", "commercial_compare", "commercial_matrix",
           "commercial_licence_add", "commercial_licence_order", "commercial_licence_check",
           "commercial_licence_remove"}
ORDER_REF = re.compile(r"txn_[a-z0-9]{26}")


def _licence_file() -> Path:
    from .service import data_dir  # service imports this module
    return data_dir() / "licence" / "licence.json"


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _read() -> dict[str, Any]:
    data = jsonfile.read_json(_licence_file(), {})
    return data if isinstance(data, dict) else {}


def _high_water(data: dict[str, Any]) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(data["high_water"]) if data.get("high_water") else None
    except (TypeError, ValueError):
        return None


def _answer(result: lf.Verification, now: dt.datetime) -> dict[str, Any]:
    return {"result": result.reason, "licence": lic.summary(result.licence, now) if result.licence else None,
            "order_ref": result.licence_id}


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 64:
        raise ValueError(f"{name} must be an edition or plan id")
    return value


class CommercialMixin:
    def _kept_licence(self, now: dt.datetime) -> lf.Verification | None:
        data = _read()
        document = data.get("document")
        if not isinstance(document, str):
            return None
        return lf.verify(document, cat.load(), now, high_water=_high_water(data))

    def _entitlements(self) -> ent.Entitlements:
        now = _now()
        kept = self._kept_licence(now)
        return ent.Entitlements(cat.load(), kept.licence if kept and kept.ok else None, now=now)

    def commercial_licence_add(self, content: str) -> dict[str, Any]:
        if not isinstance(content, str) or not content or len(content) > lf.MAX_BYTES:
            raise ValueError("A licence file is a small text file (under 64 KB)")
        now = _now()
        data = _read()
        result = lf.verify(content, cat.load(), now, high_water=_high_water(data))
        if result.ok and result.validated_at is not None:
            seen = max(filter(None, (_high_water(data), result.validated_at)))
            jsonfile.write_json(_licence_file(), {"document": content, "high_water": seen.isoformat()})
        return _answer(result, now)

    def commercial_licence_order(self, order_ref: str) -> dict[str, Any]:
        if not isinstance(order_ref, str) or not ORDER_REF.fullmatch(order_ref.strip()):
            return {"result": "bad_order", "licence": None, "order_ref": None}
        # The licence service isn't set up yet (docs/product/commercial/issuer-hosting.md): no network call.
        return {"result": "service_unavailable", "licence": None, "order_ref": order_ref.strip()}

    def commercial_licence_check(self) -> dict[str, Any]:
        now = _now()
        kept = self._kept_licence(now)
        return _answer(kept, now) if kept else {"result": "none", "licence": None, "order_ref": None}

    def commercial_licence_remove(self) -> dict[str, Any]:
        data = _read()
        if "document" in data:
            jsonfile.write_json(_licence_file(), {"high_water": data.get("high_water")})
        return {"result": "removed", "licence": None, "order_ref": None}

    def commercial_status(self) -> dict[str, Any]:
        now = _now()
        kept = self._kept_licence(now)
        service = ent.Entitlements(cat.load(), kept.licence if kept and kept.ok else None, now=now)
        return {**service.status(), "licence_kept": kept is not None,
                "licence_result": kept.reason if kept else None,
                "licence_order_ref": kept.licence_id if kept and kept.ok else None,
                "licence_checked": kept.validated_at.isoformat() if kept and kept.ok and kept.validated_at else None,
                "view_targets": ent.view_targets(service.catalog),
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
