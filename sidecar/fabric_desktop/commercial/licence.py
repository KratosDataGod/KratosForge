"""A licence's state at a moment (WR-901): what it is, not where it came from.

This module reads no files and verifies no signatures. A ``Licence`` comes from plain values (simulation
and tests) or from a signed licence document that ``licence_file.verify`` has checked (WR-913, Ed25519),
and ``state`` answers:

    none      no licence: the Community edition
    active    within its term
    trial     a trial within its days
    grace     past its end but inside the grace period: everything keeps working, with a renewal note
    expired   past the grace period: the edition falls back to Community
    revoked   withdrawn by the issuer

A licence with no end and no last_validated (a perpetual licence never checked online) stays active:
the issuer must set last_validated on every licence that is meant to be re-checked.

No state ever touches a person's own work: notebooks, projects and exports stay theirs (catalog
features marked always_available, such as platform.data.own_work).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

STATES = ("none", "active", "trial", "grace", "expired", "revoked")
DEFAULT_GRACE_DAYS = 30
# How long a cached validation lets a paid licence work offline before the app asks to reconnect.
# Past it the licence reads as grace for grace_days more, then expired (Community; nothing is locked).
OFFLINE_DAYS = 30


@dataclass(frozen=True)
class Licence:
    edition: str
    kind: str = "individual"            # catalog licence_kinds
    plan: str | None = None             # catalog plans, e.g. founding_professional
    starts: dt.datetime | None = None
    ends: dt.datetime | None = None     # None: perpetual
    grace_days: int = DEFAULT_GRACE_DAYS
    seats: int = 1
    trial: bool = False
    revoked: bool = False
    organization: str | None = None     # an organization's display name, never a tenant secret
    attributes: tuple[str, ...] = ()    # membership attributes, e.g. founding_forger
    features: tuple[str, ...] = ()      # feature-specific entitlements on top of the edition
    last_validated: dt.datetime | None = None


def _utc(value: dt.datetime) -> dt.datetime:
    return value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)


def state(licence: Licence | None, now: dt.datetime) -> str:
    """The licence's state at ``now`` (a timezone-aware time; a naive one is read as UTC)."""
    if licence is None:
        return "none"
    if licence.revoked:
        return "revoked"
    now = _utc(now)
    if licence.starts is not None and now < _utc(licence.starts):
        return "none"
    lapse = _lapse(licence)
    if lapse is not None and now >= lapse:
        return "grace" if now < lapse + dt.timedelta(days=max(0, licence.grace_days)) else "expired"
    return "trial" if licence.trial else "active"


def _lapse(licence: Licence) -> dt.datetime | None:
    """When the licence stops being active: its end, or the end of the offline window, whichever is first."""
    moments = [_utc(licence.ends)] if licence.ends is not None else []
    if licence.last_validated is not None:
        moments.append(_utc(licence.last_validated) + dt.timedelta(days=OFFLINE_DAYS))
    return min(moments) if moments else None


def effective_edition(licence: Licence | None, now: dt.datetime) -> str:
    """The edition the licence gives at ``now``: its own while active, trial or in grace; else Community."""
    return licence.edition if licence is not None and state(licence, now) in ("active", "trial", "grace") else "community"


def summary(licence: Licence | None, now: dt.datetime) -> dict[str, Any]:
    """What My KratosForge shows: no keys, no tenant ids, nothing about the person's data."""
    current = state(licence, now)
    out: dict[str, Any] = {"state": current, "edition": effective_edition(licence, now)}
    if licence is not None:
        out.update({"kind": licence.kind, "plan": licence.plan, "seats": licence.seats,
                    "organization": licence.organization, "attributes": list(licence.attributes),
                    "ends": _utc(licence.ends).isoformat() if licence.ends else None,
                    "perpetual": licence.ends is None})
        lapse = _lapse(licence)
        if current in ("active", "trial") and licence.last_validated is not None:
            out["offline_until"] = (_utc(licence.last_validated) + dt.timedelta(days=OFFLINE_DAYS)).isoformat()
        if current == "grace" and lapse is not None:
            out["grace_ends"] = (lapse + dt.timedelta(days=max(0, licence.grace_days))).isoformat()
            out["reconnect"] = licence.ends is None or lapse < _utc(licence.ends)
    return out
