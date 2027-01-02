"""Workspaces > Snowflake > Compute (Preview): the warehouses a connection's role can see, read with SHOW
WAREHOUSES as that role. SHOW needs no running warehouse, so nothing resumes and no warehouse credits are used.
Nothing here starts, stops, resizes or changes a warehouse."""

from __future__ import annotations

from typing import Any

from . import snowflake_remote

SCHEMA = 1
MAX_WAREHOUSES = 500
# Snowflake's published credits per hour for a Standard warehouse of each size, while it runs. Other types
# (Snowpark-optimized and the like) are billed at their own rates, so none is shown for them.
STANDARD_CREDITS = {"X-Small": 1, "Small": 2, "Medium": 4, "Large": 8, "X-Large": 16, "2X-Large": 32,
                    "3X-Large": 64, "4X-Large": 128, "5X-Large": 256, "6X-Large": 512}
# Snowflake lists sizes as 'X-Small', 'XSMALL' or 'Xsmall' depending on where they were set.
_SIZES = {k.replace("-", "").upper(): k for k in STANDARD_CREDITS} | {"XXLARGE": "2X-Large", "XXXLARGE": "3X-Large"}
_TEXT_MAX = 300


def _text(value: Any, limit: int = _TEXT_MAX) -> str:
    return str(value if value is not None else "").strip()[:limit]


def _count(value: Any) -> int | None:
    text = _text(value, 20)
    return int(text) if text.isdigit() else None


def _flag(value: Any) -> bool | None:
    text = _text(value, 10).lower()
    return True if text == "true" else False if text == "false" else None


def _size(value: Any) -> str:
    text = _text(value, 20)
    return _SIZES.get(text.replace("-", "").upper(), text)


def _warehouse(row: dict[str, Any]) -> dict[str, Any]:
    size = _size(row.get("size"))
    kind = _text(row.get("type"), 40).upper()
    suspend = _count(row.get("auto_suspend"))
    rate = STANDARD_CREDITS.get(size) if kind in ("STANDARD", "") else None
    return {"name": _text(row.get("name"), 255), "state": _text(row.get("state"), 30).lower(), "size": size,
            "type": {"STANDARD": "Standard", "SNOWPARK-OPTIMIZED": "Snowpark-optimized"}.get(kind, _text(row.get("type"), 40)),
            "auto_suspend": suspend or None, "auto_resume": _flag(row.get("auto_resume")),
            "running": _count(row.get("running")), "queued": _count(row.get("queued")),
            "min_clusters": _count(row.get("min_cluster_count")), "max_clusters": _count(row.get("max_cluster_count")),
            "scaling_policy": _text(row.get("scaling_policy"), 30).capitalize(),
            "resource_monitor": "" if _text(row.get("resource_monitor")).lower() in ("", "null") else _text(row.get("resource_monitor"), 255),
            "owner": _text(row.get("owner"), 255), "comment": _text(row.get("comment")),
            "credits_per_hour": rate}


def warehouses(conn: dict[str, Any], client: Any) -> dict[str, Any]:
    """Every warehouse the connection's role sees, sorted by name, from one SHOW WAREHOUSES sent with the
    connection's role and no warehouse."""
    role = str(conn.get("role") or "")
    found = snowflake_remote.rows(client.statement("SHOW WAREHOUSES", role=role))
    items = sorted((_warehouse(r) for r in found if r.get("name")), key=lambda w: w["name"].upper())
    return {"schema": SCHEMA, "role": role, "account": str(conn.get("account") or ""),
            "connection_warehouse": str(conn.get("warehouse") or ""),
            "items": items[:MAX_WAREHOUSES], "more": len(items) > MAX_WAREHOUSES}
