"""Signed licence documents, verified offline (WR-913).

A licence document is a small JSON file the issuer signs with an Ed25519 key (the established scheme in
the ``cryptography`` package; nothing custom). The desktop app only ever holds public keys: the signing
key lives with the issuer and is never shipped, cached or generated on the desktop for real licences.

    {"format": "kratosforge-licence@1",
     "key_id": "<which issuer key signed it>",
     "payload": "<base64url of the payload's JSON bytes>",
     "signature": "<base64url of the 64-byte Ed25519 signature over those exact bytes>"}

Signing the exact payload bytes (not a re-serialised object) leaves nothing to canonicalise.

Time rules (Security condition): ``last_validated`` comes only from the signed ``validated_at`` and is
capped at ``now``; the local clock and any cache are never trusted to extend a licence. A local clock
more than ``CLOCK_SKEW`` behind the signed time, or behind the latest signed time the app has already
seen (``high_water``, kept by the caller), is refused as a clock rollback.

``TRUSTED_KEYS`` is empty: no production key exists until the product owner approves the provider and
the issuer (catalog D3). Until then every document is ``untrusted_key`` unless a caller passes keys
explicitly (tests, the sandbox issuer). A refused document never blocks anything: the edition is
Community, and Community Preview keeps every built capability usable.

Pure: verifies bytes it is given. No disk, no network, no stored state.
"""

from __future__ import annotations

import base64
import binascii
import datetime as dt
import json
from dataclasses import dataclass, field
from typing import Any, Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .catalog import Catalog
from .licence import DEFAULT_GRACE_DAYS, Licence

FORMAT = "kratosforge-licence@1"
MAX_BYTES = 64 * 1024
CLOCK_SKEW = dt.timedelta(minutes=10)
SANDBOX_PREFIX = "sandbox-"
# key_id -> raw 32-byte Ed25519 public key. Empty on purpose: see the module docstring.
TRUSTED_KEYS: dict[str, bytes] = {}

REASONS = ("ok", "malformed", "unknown_format", "untrusted_key", "bad_signature", "bad_payload",
           "clock_rollback")
_REQUIRED: dict[str, type] = {"licence_id": str, "edition": str, "kind": str, "issued_at": str, "validated_at": str}
_OPTIONAL: dict[str, type] = {"plan": str, "starts": str, "ends": str, "grace_days": int, "seats": int, "trial": bool,
             "revoked": bool, "organization": str, "attributes": list, "features": list, "subject": str}


@dataclass(frozen=True)
class Verification:
    reason: str
    licence: Licence | None = None
    key_id: str | None = None
    licence_id: str | None = None
    validated_at: dt.datetime | None = None
    problems: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        return self.reason == "ok"

    def as_dict(self) -> dict[str, Any]:
        """For the CLI and logs: no signature, no payload, no subject."""
        return {"ok": self.ok, "reason": self.reason, "key_id": self.key_id, "licence_id": self.licence_id,
                "validated_at": self.validated_at.isoformat() if self.validated_at else None,
                "problems": list(self.problems)}


def b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64d(text: str) -> bytes:
    if not isinstance(text, str) or not text.isascii():
        raise ValueError("not base64url text")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _time(value: str, name: str) -> dt.datetime:
    try:
        moment = dt.datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{name} is not an ISO time") from None
    return moment if moment.tzinfo else moment.replace(tzinfo=dt.timezone.utc)


def _utc(value: dt.datetime) -> dt.datetime:
    return value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)


def _payload_problems(data: Any, catalog: Catalog) -> list[str]:
    if not isinstance(data, dict):
        return ["payload is not an object"]
    problems = []
    for name, kind in _REQUIRED.items():
        if not isinstance(data.get(name), kind) or (kind is str and not data[name].strip()):
            problems.append(f"payload.{name} is missing or not a {kind.__name__}")
    for name, value in data.items():
        if name in _REQUIRED:
            continue
        optional = _OPTIONAL.get(name)
        if optional is None:
            problems.append(f"payload.{name} is not a known field")
        elif value is not None and (not isinstance(value, optional) or (optional is int and isinstance(value, bool))):
            problems.append(f"payload.{name} is not a {optional.__name__}")
    if problems:
        return problems
    editions = {e["id"] for e in catalog.editions}
    plans = {p["id"] for p in catalog.plans}
    attributes = {a["id"] for a in catalog.membership_attributes}
    features = {f.id for f in catalog.features}
    if data["edition"] not in editions:
        problems.append("payload.edition is not a catalog edition")
    if data["kind"] not in catalog.licence_kinds:
        problems.append("payload.kind is not a catalog licence kind")
    if data.get("plan") is not None and data["plan"] not in plans:
        problems.append("payload.plan is not a catalog plan")
    for name, known in (("attributes", attributes), ("features", features)):
        values = data.get(name) or []
        if not all(isinstance(v, str) and v in known for v in values):
            problems.append(f"payload.{name} has an unknown entry")
    for name, low in (("seats", 1), ("grace_days", 0)):
        value = data.get(name)
        if value is not None and not (low <= value <= 1_000_000):
            problems.append(f"payload.{name} is out of range")
    for name in ("issued_at", "validated_at", "starts", "ends"):
        if data.get(name) is not None:
            try:
                _time(data[name], name)
            except ValueError as exc:
                problems.append(f"payload.{exc}")
    return problems


def verify(document: bytes | str, catalog: Catalog, now: dt.datetime, *,
           keys: Mapping[str, bytes] | None = None, high_water: dt.datetime | None = None) -> Verification:
    """Check a licence document's signature, payload and times; build its ``Licence`` when all hold.

    ``keys`` defaults to ``TRUSTED_KEYS``; a sandbox key id is never accepted from the default store.
    ``high_water`` is the latest ``validated_at`` the caller has already accepted, for rollback checks.
    """
    now = _utc(now)
    raw = document.encode("utf-8") if isinstance(document, str) else document
    if not isinstance(raw, (bytes, bytearray)) or len(raw) > MAX_BYTES:
        return Verification("malformed", problems=("document is empty, too large or not text",))
    try:
        envelope = json.loads(raw)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return Verification("malformed", problems=("document is not JSON",))
    if not isinstance(envelope, dict) or set(envelope) != {"format", "key_id", "payload", "signature"}:
        return Verification("malformed", problems=("document needs exactly format, key_id, payload, signature",))
    if envelope["format"] != FORMAT:
        return Verification("unknown_format", problems=(f"format must be {FORMAT}",))
    key_id = envelope["key_id"]
    if not isinstance(key_id, str) or not 0 < len(key_id) <= 64:
        return Verification("malformed", problems=("key_id must be a short string",))
    store = TRUSTED_KEYS if keys is None else keys
    public = store.get(key_id)
    if public is None or (keys is None and key_id.startswith(SANDBOX_PREFIX)):
        return Verification("untrusted_key", key_id=key_id, problems=("no trusted public key for key_id",))
    try:
        payload_bytes, signature = b64d(envelope["payload"]), b64d(envelope["signature"])
    except (ValueError, binascii.Error):
        return Verification("malformed", key_id=key_id, problems=("payload or signature is not base64url",))
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(signature, payload_bytes)
    except (InvalidSignature, ValueError):
        return Verification("bad_signature", key_id=key_id, problems=("signature does not match",))
    try:
        data = json.loads(payload_bytes)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return Verification("bad_payload", key_id=key_id, problems=("payload is not JSON",))
    problems = _payload_problems(data, catalog)
    if problems:
        return Verification("bad_payload", key_id=key_id, problems=tuple(problems))
    validated_at = _time(data["validated_at"], "validated_at")
    seen = max(validated_at, _utc(high_water)) if high_water is not None else validated_at
    if now + CLOCK_SKEW < seen:
        return Verification("clock_rollback", key_id=key_id, licence_id=data["licence_id"],
                            validated_at=validated_at,
                            problems=("this computer's clock is behind the last signed licence time",))
    licence = Licence(
        edition=data["edition"], kind=data["kind"], plan=data.get("plan"),
        starts=_time(data["starts"], "starts") if data.get("starts") else None,
        ends=_time(data["ends"], "ends") if data.get("ends") else None,
        grace_days=data.get("grace_days") if data.get("grace_days") is not None else DEFAULT_GRACE_DAYS,
        seats=data["seats"] if data.get("seats") is not None else 1, trial=bool(data.get("trial")), revoked=bool(data.get("revoked")),
        organization=data.get("organization"), attributes=tuple(data.get("attributes") or ()),
        features=tuple(data.get("features") or ()),
        # Security condition: from the signed response only, and never later than now.
        last_validated=min(validated_at, now),
    )
    return Verification("ok", licence=licence, key_id=key_id, licence_id=data["licence_id"],
                        validated_at=validated_at)
