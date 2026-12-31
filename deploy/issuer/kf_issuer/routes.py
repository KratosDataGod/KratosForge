"""HTTP route handling for the licence issuer, kept out of the Azure Functions wiring so it can be tested.

``function_app.py`` only turns these results into HTTP responses. Each handler returns
``(status, body, headers)``; nothing secret is ever in ``body`` or ``headers``.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping

from .issuer import Issuer

ORDER_REF = re.compile(r"txn_[a-z0-9]{26}")   # a Paddle transaction id; nothing else reaches the store
MAX_ORDER_REF = 64
NOT_FOUND: tuple[int, bytes, dict[str, str]] = (404, b"not found", {})


def webhook(issuer: Issuer, headers: Mapping[str, str], body: bytes,
            now: dt.datetime) -> tuple[int, bytes, dict[str, str]]:
    """POST /api/paddle/webhook: hand a Paddle notification to the issuer."""
    status, outcome = issuer.handle(headers, body, now)
    return status, outcome.encode("utf-8"), {}


def licence(order_ref: object, issuer: Issuer, now: dt.datetime) -> tuple[int, bytes, dict[str, str]]:
    """GET /api/licence/{order_ref}: a freshly signed licence document, or 404.

    A value that isn't a Paddle transaction id in shape (wrong prefix, path-like, encoded, too long, not text)
    is refused before the store is read, with the same 404 as an unknown order, so the route says nothing
    about which orders exist.
    """
    if not isinstance(order_ref, str) or len(order_ref) > MAX_ORDER_REF or not ORDER_REF.fullmatch(order_ref):
        return NOT_FOUND
    try:
        document = issuer.document(order_ref, now)
    except LookupError:
        return NOT_FOUND
    return 200, document, {"Content-Type": "application/json", "Cache-Control": "no-store"}
