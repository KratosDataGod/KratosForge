"""The billing boundary (WR-914): the app knows a licence document, never a payment provider.

Whatever sells a licence (a merchant of record, a reseller, an invoice paid by bank transfer, a partner)
sits behind one small interface, ``LicenceSource``: given a request, it returns the bytes of a signed
licence document. The app then verifies those bytes offline (``licence_file.verify``) like any other
document. No provider SDK, account, card data, price or webhook ever reaches the desktop app, and
swapping providers changes only the issuer side.

Only one source exists here: ``SandboxIssuer``, for tests and simulated walk-throughs. It makes a fresh
Ed25519 key in memory each time it is created, never writes it anywhere, and names it with the
``sandbox-`` prefix, which ``verify`` never accepts from the app's trusted keys. A real provider adapter
needs the product owner's go on the provider (catalog D3) and lives on the issuer side, not in this app.

Pure apart from key generation: no disk, no network.
"""

from __future__ import annotations

import datetime as dt
import json
import secrets
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from .catalog import Catalog
from .licence_file import FORMAT, SANDBOX_PREFIX, Verification, b64e, verify


@dataclass(frozen=True)
class LicenceRequest:
    """What the app sends a source: a reference the seller gave the person, and a pseudonymous subject.

    ``order_ref`` is the seller's own reference (an order or invoice number). ``subject`` is an opaque id
    the issuer chose; never an email address, name or tenant id.
    """

    order_ref: str
    subject: str | None = None


class LicenceSource(Protocol):
    name: str

    def fetch(self, request: LicenceRequest) -> bytes:
        """The signed licence document for ``request``; raise ``LookupError`` when there is none."""
        ...


def activate(source: LicenceSource, request: LicenceRequest, catalog: Catalog, now: dt.datetime, *,
             keys: Mapping[str, bytes] | None = None, high_water: dt.datetime | None = None
             ) -> tuple[bytes | None, Verification]:
    """Fetch a document from ``source`` and verify it. The caller stores the bytes only when it verifies."""
    try:
        document = source.fetch(request)
    except LookupError as exc:
        return None, Verification("malformed", problems=(f"no licence for that reference ({exc.__class__.__name__})",))
    return document, verify(document, catalog, now, keys=keys, high_water=high_water)


class SandboxIssuer:
    """A simulated issuer: signs documents with a key that exists only in this object's memory."""

    name = "sandbox"

    def __init__(self) -> None:
        self._key = Ed25519PrivateKey.generate()
        self.key_id = SANDBOX_PREFIX + secrets.token_hex(4)
        self._orders: dict[str, dict[str, Any]] = {}

    def public_key(self) -> bytes:
        return self._key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)

    def keys(self) -> dict[str, bytes]:
        """The explicit key map a test or walk-through passes to ``verify``."""
        return {self.key_id: self.public_key()}

    def sign(self, payload: dict[str, Any]) -> bytes:
        body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        envelope = {"format": FORMAT, "key_id": self.key_id, "payload": b64e(body),
                    "signature": b64e(self._key.sign(body))}
        return json.dumps(envelope).encode("utf-8")

    def record(self, order_ref: str, payload: dict[str, Any]) -> None:
        """Simulate a sale: the next ``fetch`` for ``order_ref`` returns a document for ``payload``."""
        self._orders[order_ref] = dict(payload)

    def fetch(self, request: LicenceRequest) -> bytes:
        payload = self._orders.get(request.order_ref)
        if payload is None:
            raise LookupError(request.order_ref)
        return self.sign(payload)


def sandbox_payload(edition: str, now: dt.datetime, *, days: int = 365, kind: str = "individual",
                    **extra: Any) -> dict[str, Any]:
    """A plausible payload for simulations: a licence id, issue and validation times, and an end date."""
    now = now if now.tzinfo else now.replace(tzinfo=dt.timezone.utc)
    stamp = now.isoformat()
    payload: dict[str, Any] = {"licence_id": "sbx-" + secrets.token_hex(6), "edition": edition, "kind": kind,
                               "issued_at": stamp, "validated_at": stamp,
                               "ends": (now + dt.timedelta(days=days)).isoformat()}
    payload.update(extra)
    return payload
