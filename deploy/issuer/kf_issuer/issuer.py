"""The issuer: Paddle events in, licence records kept, signed licence documents out.

``handle`` answers a webhook request:

    401  the signature fails; nothing changes
    400  the signed body isn't an event
    409  a cancel or refund arrived before its purchase; not marked, so Paddle retries it
    200  handled, duplicate, stale or ignored, so Paddle stops retrying

It is idempotent on ``event_id`` and applies an event to a record only when its ``occurred_at`` is not
older than the last one applied, since Paddle doesn't guarantee order.

``document`` signs a fresh ``kratosforge-licence@1`` document for an order with ``validated_at`` = now:
fetching it again is how the app revalidates. Its format must match what the app verifies
(sidecar/fabric_desktop/commercial/licence_file.py); the tests check one against the other.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from . import paddle
from .store import Record, Store

FORMAT = "kratosforge-licence@1"


LOG_KEEP = 200

@dataclass(frozen=True)
class Product:
    """What a Paddle price sells. One-time prices give ``days`` of use; subscriptions follow the period."""

    edition: str
    kind: str = "individual"
    seats: int = 1
    plan: str | None = None
    days: int = 365


@dataclass
class Issuer:
    signing_key: Ed25519PrivateKey      # from the host's secret store, never a file in the repo
    key_id: str
    webhook_secret: bytes               # the Paddle notification destination's secret
    subject_salt: bytes                 # turns a Paddle customer id into a pseudonymous subject
    products: Mapping[str, Product]     # Paddle price id -> what it sells
    store: Store
    # Short outcomes only (no bodies, ids of people or secrets), and only the latest LOG_KEEP, so junk posts can't grow memory.
    log: deque[str] = field(default_factory=lambda: deque(maxlen=LOG_KEEP))

    def handle(self, headers: Mapping[str, str], body: bytes, now: dt.datetime) -> tuple[int, str]:
        signature = next((v for k, v in headers.items() if k.lower() == "paddle-signature"), None)
        try:
            paddle.verify_signature(signature, body, self.webhook_secret, now)
        except paddle.SignatureError:
            self.log.append("rejected: signature")
            return 401, "invalid signature"
        try:
            event = paddle.parse(body)
        except ValueError:
            self.log.append("rejected: not an event")
            return 400, "not an event"
        if self.store.seen(event.event_id):
            self.log.append("duplicate")
            return 200, "duplicate"
        outcome = self._apply(paddle.interpret(event), event.occurred_at)
        if outcome.startswith("retry"):
            # An end or refund that arrived before its purchase: not marked, so Paddle's retry (or a
            # replay) applies it once the purchase is in.
            self.log.append(outcome)
            return 409, outcome
        self.store.mark(event.event_id)
        self.log.append(outcome)
        return 200, outcome

    def _apply(self, action: paddle.Action, occurred: dt.datetime) -> str:
        if action.kind == "issue":
            products = [self.products[p] for p in action.price_ids if p in self.products]
            if not products or action.transaction_id is None:
                # Marked as seen like any handled event, so fixing PADDLE_PRICES later does not issue it on a
                # replay: re-send that transaction from Paddle as a new event, or issue it by hand.
                return "ignored: no known price"
            product = products[0]
            existing = self.store.get(action.transaction_id)
            if existing is not None:
                return "ignored: already issued"
            ends = action.ends or (occurred + dt.timedelta(days=product.days))
            self.store.put(Record(order_ref=action.transaction_id, edition=product.edition, kind=product.kind,
                                  subject=self._subject(action.customer_id), issued_at=occurred,
                                  starts=action.starts, ends=ends, seats=product.seats, plan=product.plan,
                                  subscription_id=action.subscription_id, updated_at=occurred))
            return "issued"
        if action.kind == "end" and action.subscription_id:
            record = self.store.by_subscription(action.subscription_id)
            if record is None:
                # Also the answer for a cancel of a purchase that was ignored (unknown price): Paddle retries
                # with backoff and then stops, which is harmless; nothing is stored for it.
                return "retry: unknown subscription"
            if record.updated_at and occurred < record.updated_at:
                return "ignored: stale"
            new_end = min(record.ends, action.ends) if record.ends and action.ends else (action.ends or record.ends)
            self.store.put(record.but(ends=new_end, updated_at=occurred))
            return "ended"
        if action.kind == "revoke" and action.transaction_id:
            record = self.store.get(action.transaction_id)
            if record is None:
                return "retry: unknown transaction"
            self.store.put(record.but(revoked=True, updated_at=max(occurred, record.updated_at or occurred)))
            return "revoked"
        return "ignored"

    def _subject(self, customer_id: str | None) -> str:
        raw = (customer_id or "").encode("utf-8")
        return "sub_" + hmac.new(self.subject_salt, raw, hashlib.sha256).hexdigest()[:24]

    def document(self, order_ref: str, now: dt.datetime) -> bytes:
        """A freshly signed licence document for ``order_ref``; ``LookupError`` when there is no such order."""
        record = self.store.get(order_ref)
        if record is None:
            raise LookupError(order_ref)
        payload: dict[str, Any] = {
            "licence_id": record.order_ref, "edition": record.edition, "kind": record.kind,
            "subject": record.subject, "issued_at": record.issued_at.isoformat(),
            "validated_at": now.isoformat(), "seats": record.seats, "revoked": record.revoked}
        for name in ("starts", "ends"):
            value = getattr(record, name)
            if value is not None:
                payload[name] = value.isoformat()
        if record.plan:
            payload["plan"] = record.plan
        body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        envelope = {"format": FORMAT, "key_id": self.key_id, "payload": _b64(body),
                    "signature": _b64(self.signing_key.sign(body))}
        return json.dumps(envelope).encode("utf-8")


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
