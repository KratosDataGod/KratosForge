"""What the issuer keeps: events already handled, and one licence record per order.

A real host backs this with its own store (a table, KV). ``MemoryStore`` is for tests and dry runs. A
record holds no email, name or card data: a pseudonymous subject, the licence terms and Paddle ids.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field, replace
from typing import Protocol


@dataclass(frozen=True)
class Record:
    order_ref: str                      # the Paddle transaction id the person was given
    edition: str
    kind: str
    subject: str                        # pseudonymous, from the customer id and a salt
    issued_at: dt.datetime
    starts: dt.datetime | None = None
    ends: dt.datetime | None = None
    seats: int = 1
    plan: str | None = None
    subscription_id: str | None = None
    revoked: bool = False
    updated_at: dt.datetime | None = None   # occurred_at of the last event applied

    def but(self, **changes: object) -> Record:
        return replace(self, **changes)  # type: ignore[arg-type]


class Store(Protocol):
    def seen(self, event_id: str) -> bool: ...
    def mark(self, event_id: str) -> None: ...
    def get(self, order_ref: str) -> Record | None: ...
    def put(self, record: Record) -> None: ...
    def by_subscription(self, subscription_id: str) -> Record | None: ...


@dataclass
class MemoryStore:
    events: set[str] = field(default_factory=set)
    records: dict[str, Record] = field(default_factory=dict)

    def seen(self, event_id: str) -> bool:
        return event_id in self.events

    def mark(self, event_id: str) -> None:
        self.events.add(event_id)

    def get(self, order_ref: str) -> Record | None:
        return self.records.get(order_ref)

    def put(self, record: Record) -> None:
        self.records[record.order_ref] = record

    def by_subscription(self, subscription_id: str) -> Record | None:
        """The newest order for a subscription (renewals add orders)."""
        matches = [r for r in self.records.values() if r.subscription_id == subscription_id]
        return max(matches, key=lambda r: r.issued_at) if matches else None
