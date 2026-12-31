"""Paddle Billing webhooks: check the signature, read the event, say what it means for a licence.

Signature (developer.paddle.com/webhooks/about/signature-verification): the ``Paddle-Signature`` header
is ``ts=<unix seconds>;h1=<hex>``, and h1 is HMAC-SHA256 over ``<ts>:<raw body>`` with the notification
destination's secret key. More than one h1 may appear while a secret rotates; any match passes. The
timestamp must be within ``TOLERANCE`` of now, so a captured request can't be replayed later.

Only the raw body bytes are signed: they are checked before anything is parsed.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any

TOLERANCE = dt.timedelta(seconds=5)
MAX_BODY = 256 * 1024
# Adjustment actions that take a licence back once Paddle approves them.
REVOKING_ACTIONS = ("refund", "chargeback")


class SignatureError(ValueError):
    """The request is not from Paddle, or is too old: answer 401 and do nothing."""


def verify_signature(header: str | None, body: bytes, secret: bytes, now: dt.datetime,
                     tolerance: dt.timedelta = TOLERANCE) -> None:
    if not header or not secret or len(body) > MAX_BODY:
        raise SignatureError("missing signature, secret, or body too large")
    ts: str | None = None
    h1s: list[str] = []
    for part in header.split(";"):
        key, _, value = part.strip().partition("=")
        if key == "ts":
            ts = value
        elif key == "h1" and value:
            h1s.append(value)
    if ts is None or not ts.isascii() or not ts.isdigit() or len(ts) > 12 or not h1s:
        raise SignatureError("malformed signature header")
    try:
        signed_at = dt.datetime.fromtimestamp(int(ts), dt.UTC)
    except (ValueError, OverflowError, OSError) as exc:
        raise SignatureError("malformed signature header") from exc
    if abs(now - signed_at) > tolerance:
        raise SignatureError("signature timestamp outside tolerance")
    expected = hmac.new(secret, ts.encode("ascii") + b":" + body, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, h1) for h1 in h1s):
        raise SignatureError("signature does not match")


def sign(body: bytes, secret: bytes, now: dt.datetime) -> str:
    """A Paddle-style header for ``body``: for tests and recorded sandbox replays only."""
    ts = str(int(now.timestamp()))
    return f"ts={ts};h1=" + hmac.new(secret, ts.encode("ascii") + b":" + body, hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class Event:
    event_id: str
    event_type: str
    occurred_at: dt.datetime
    data: dict[str, Any]


def _time(value: Any) -> dt.datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = dt.datetime.fromisoformat(value)  # Python 3.11+ reads a trailing Z
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=dt.UTC)


def parse(body: bytes) -> Event:
    """The event envelope; ``ValueError`` when it isn't one."""
    try:
        raw = json.loads(body)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ValueError("body is not JSON") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("data"), dict):
        raise ValueError("not a Paddle event")  # noqa: TRY004 - callers treat any bad envelope as ValueError
    event_id, event_type = raw.get("event_id"), raw.get("event_type")
    if not isinstance(event_id, str) or not event_id or not isinstance(event_type, str):
        raise ValueError("event_id and event_type are required")
    occurred = _time(raw.get("occurred_at"))
    if occurred is None:
        raise ValueError("occurred_at is required")
    return Event(event_id, event_type, occurred, raw["data"])


@dataclass(frozen=True)
class Action:
    """What an event means: ``issue`` a licence for a transaction, ``end`` a subscription's licence at a
    time, ``revoke`` a transaction's licence, or ``ignore``."""

    kind: str
    transaction_id: str | None = None
    subscription_id: str | None = None
    customer_id: str | None = None
    price_ids: tuple[str, ...] = ()
    starts: dt.datetime | None = None
    ends: dt.datetime | None = None
    reason: str = ""


def interpret(event: Event) -> Action:
    data = event.data
    if event.event_type == "transaction.completed":
        raw_items = data.get("items")
        items: list[Any] = raw_items if isinstance(raw_items, list) else []
        prices = tuple(str(i["price"]["id"]) for i in items
                       if isinstance(i, dict) and isinstance(i.get("price"), dict) and i["price"].get("id"))
        raw_period = data.get("billing_period")
        period: dict[str, Any] = raw_period if isinstance(raw_period, dict) else {}
        if not isinstance(data.get("id"), str) or not prices:
            return Action("ignore", reason="transaction without id or prices")
        return Action("issue", transaction_id=data["id"], subscription_id=data.get("subscription_id"),
                      customer_id=data.get("customer_id"), price_ids=prices,
                      starts=_time(period.get("starts_at")), ends=_time(period.get("ends_at")))
    if event.event_type == "subscription.canceled":
        if not isinstance(data.get("id"), str):
            return Action("ignore", reason="subscription without id")
        return Action("end", subscription_id=data["id"], ends=_time(data.get("canceled_at")) or event.occurred_at)
    if event.event_type in ("adjustment.created", "adjustment.updated"):
        if data.get("action") in REVOKING_ACTIONS and data.get("status") == "approved" \
                and isinstance(data.get("transaction_id"), str):
            return Action("revoke", transaction_id=data["transaction_id"], reason=str(data["action"]))
        return Action("ignore", reason="adjustment not an approved refund or chargeback")
    return Action("ignore", reason=f"{event.event_type} not used")
