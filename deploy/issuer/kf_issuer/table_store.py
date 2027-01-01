"""A ``Store`` on two Azure Table Storage tables (the function app's own storage account).

The table clients are passed in (``azure.data.tables.TableClient`` on the host, a fake in tests), so this
module imports no Azure SDK and makes no network call by itself.

    events     PartitionKey "evt", RowKey event_id                      events already handled
    licences   PartitionKey "lic", RowKey order_ref, plus the terms     one record per order
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Protocol

from .store import Record

_TIMES = ("issued_at", "starts", "ends", "updated_at")


class TableClient(Protocol):
    def get_entity(self, partition_key: str, row_key: str) -> dict[str, Any]: ...
    def upsert_entity(self, entity: dict[str, Any]) -> Any: ...
    def query_entities(self, query_filter: str, *, parameters: dict[str, Any]) -> Any: ...


def _missing(exc: Exception) -> bool:
    # azure.core.exceptions.ResourceNotFoundError, matched by name so this module needs no SDK import.
    return type(exc).__name__ in ("ResourceNotFoundError", "KeyError")


class TableStore:
    def __init__(self, events: TableClient, licences: TableClient) -> None:
        self._events = events
        self._licences = licences

    def seen(self, event_id: str) -> bool:
        try:
            self._events.get_entity("evt", event_id)
        except Exception as exc:
            if _missing(exc):
                return False
            raise
        return True

    def mark(self, event_id: str) -> None:
        self._events.upsert_entity({"PartitionKey": "evt", "RowKey": event_id})

    def get(self, order_ref: str) -> Record | None:
        try:
            return _record(self._licences.get_entity("lic", order_ref))
        except Exception as exc:
            if _missing(exc):
                return None
            raise

    def put(self, record: Record) -> None:
        entity: dict[str, Any] = {"PartitionKey": "lic", "RowKey": record.order_ref}
        for name in ("edition", "kind", "subject", "seats", "plan", "subscription_id", "revoked"):
            value = getattr(record, name)
            if value is not None:
                entity[name] = value
        for name in _TIMES:
            value = getattr(record, name)
            if value is not None:
                entity[name] = value.isoformat()
        self._licences.upsert_entity(entity)

    def by_subscription(self, subscription_id: str) -> Record | None:
        rows = self._licences.query_entities("PartitionKey eq 'lic' and subscription_id eq @sub",
                                             parameters={"sub": subscription_id})
        records = [_record(row) for row in rows]
        return max(records, key=lambda r: r.issued_at) if records else None


def _time(value: Any) -> dt.datetime | None:
    return dt.datetime.fromisoformat(value) if isinstance(value, str) and value else None


def _record(row: dict[str, Any]) -> Record:
    issued = _time(row.get("issued_at"))
    if issued is None:
        raise ValueError("licence row without issued_at")
    return Record(order_ref=row["RowKey"], edition=row["edition"], kind=row["kind"], subject=row["subject"],
                  issued_at=issued, starts=_time(row.get("starts")), ends=_time(row.get("ends")),
                  seats=int(row.get("seats", 1)), plan=row.get("plan"), subscription_id=row.get("subscription_id"),
                  revoked=bool(row.get("revoked", False)), updated_at=_time(row.get("updated_at")))
