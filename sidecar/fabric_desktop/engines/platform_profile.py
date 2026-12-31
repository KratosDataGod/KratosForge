"""The SQL page's Profile tab for a run on a Databricks SQL warehouse or a Snowflake warehouse (PB-152,
WR-1144, Preview; tested against fakes, not a live warehouse).

It's read only when the person opens the tab, for a run that finished, by the statement id the warehouse
gave that run:

- **Snowflake**: one more SELECT on the same warehouse, ``TABLE(GET_QUERY_OPERATOR_STATS('<query id>'))``.
  A table function is a query, so it runs on the warehouse and uses credits while it runs, as the run
  did; the run's own approval for that warehouse covers it, and nothing else does (ADR-003). Snowflake
  answers only for a query the role ran or can monitor, from the last 14 days.
- **Databricks**: query history, ``GET /api/2.0/sql/history/queries`` filtered to the statement id with
  its metrics. A GET request that uses no compute, though a just-finished query can take a few seconds
  to be listed.

Only numbers, operator names and table names come back; never rows, never the query's text, never a
token. A link opens the platform's own full profile.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .. import redact
from .authorization import require
from .contract import Unsupported
from .snowflake_objects import _int, _text, read_rows
from .snowflake_warehouse import SNOWFLAKE_SQL, target_for

SCHEMA = "kratosforge.platform-profile/1"
MAX_STEPS = 200
STATEMENT_SECONDS = 60
_ERROR_MAX = 300
# A Snowflake query id and a Databricks statement id are UUIDs: only letters, digits and hyphens are ever put
# into the SQL string or the URL, so the id can't end the quoted string or the address's path.
_ID = re.compile(r"[0-9A-Za-z][0-9A-Za-z-]{0,63}")
_ACCOUNT = re.compile(r"([A-Za-z0-9_]+)-([A-Za-z0-9_]+)")  # org-account, as Snowsight's address names it

_SF_SQL = ("SELECT operator_id, operator_type, operator_statistics, execution_time_breakdown, operator_attributes "
           "FROM TABLE(GET_QUERY_OPERATOR_STATS('{id}')) ORDER BY operator_id")


class ProfileUnavailable(Exception):
    """The warehouse has no profile to give for this run; the message says why and what to do."""


def checked_id(value: Any) -> str:
    text = str(value or "")
    if not _ID.fullmatch(text):
        raise ValueError("This run has no statement id from the warehouse, so it has no profile to read.")
    return text


def _json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(str(value or "") or "{}")
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _sub(parent: dict[str, Any], key: str) -> dict[str, Any]:
    """``parent[key]`` when it is an object, otherwise an empty one."""
    value = parent.get(key)
    return value if isinstance(value, dict) else {}


def _num(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if number == number and number not in (float("inf"), float("-inf")) else 0.0


def _snowflake_note(kind: str, stats: dict[str, Any], attrs: dict[str, Any]) -> tuple[str, str]:
    """(the step's name, with its table, and a short note) from GET_QUERY_OPERATOR_STATS' JSON columns."""
    table = _text(attrs.get("table_name") or "", 200)
    name = f"{kind} {table}".strip()
    pruning = _sub(stats, "pruning")
    scanned, total = _int(pruning.get("partitions_scanned")), _int(pruning.get("partitions_total"))
    if scanned is not None and total:
        pruned = round(100 * (total - scanned) / total)
        return name, f"{scanned:,} of {total:,} partitions read ({pruned}% pruned)"
    keys = attrs.get("grouping_keys") or attrs.get("sort_keys") or attrs.get("equality_join_condition")
    if isinstance(keys, list):
        keys = ", ".join(_text(k, 80) for k in keys[:4])
    return name, _text(keys or "", 160)


def snowflake_profile(connection: dict[str, Any], authorization: Any, query_id: str, client: Any,
                      seconds: float | None = None) -> dict[str, Any]:
    """The run's steps, most time first, and its totals, read with GET_QUERY_OPERATOR_STATS on the
    connection's warehouse."""
    query_id = checked_id(query_id)
    warehouse = str(connection.get("warehouse") or "")
    if not warehouse:
        raise Unsupported("This Snowflake connection has no warehouse. Pick one for it in Settings > Connections.")
    require(SNOWFLAKE_SQL, target_for(connection, warehouse), authorization)
    role = str(connection.get("role") or "")
    try:
        answer = client.statement(_SF_SQL.format(id=query_id), role=role, database=str(connection.get("database") or ""),
                                  warehouse=warehouse, timeout=STATEMENT_SECONDS, max_wait=STATEMENT_SECONDS + 30)
        rows = read_rows(client, answer, MAX_STEPS + 1)
    except Exception as exc:  # noqa: BLE001 - Snowflake's own words, without a token, under ours
        text = redact.secrets(str(exc))
        if re.search(r"privilege|not authorized|does not exist or not authorized|access", text, re.IGNORECASE):
            raise ProfileUnavailable(
                f"Role {role or 'on this connection'} can't read this query's profile. To see it, the role needs "
                f"MONITOR on {warehouse} or must own the query. Ask your Snowflake admin. The results are unaffected."
            ) from None
        raise ProfileUnavailable(f"Snowflake didn't give this run's profile: {text[:_ERROR_MAX]}") from None
    if not rows:
        raise ProfileUnavailable("No profile for this run. Snowflake listed no steps for it: it may have answered "
                                 "from its result cache, so no steps ran on the warehouse.")
    steps: list[dict[str, Any]] = []
    scanned_bytes, spilled, parts_read, parts_total = 0, 0, 0, 0
    for r in rows[:MAX_STEPS]:
        stats, attrs = _json(r.get("operator_statistics")), _json(r.get("operator_attributes"))
        timing = _json(r.get("execution_time_breakdown"))
        io = _sub(stats, "io")
        spill = _sub(stats, "spilling")
        pruning = _sub(stats, "pruning")
        scanned_bytes += _int(io.get("bytes_scanned")) or 0
        spilled += (_int(spill.get("bytes_spilled_local_storage")) or 0) + (_int(spill.get("bytes_spilled_remote_storage")) or 0)
        parts_read += _int(pruning.get("partitions_scanned")) or 0
        parts_total += _int(pruning.get("partitions_total")) or 0
        kind = _text(r.get("operator_type") or "Step", 60)
        name, note = _snowflake_note(kind, stats, attrs)
        rows_out = stats.get("output_rows")
        steps.append({"id": _int(r.get("operator_id")), "name": name, "share": _num(timing.get("overall_percentage")),
                      "rows": _int(rows_out), "note": note})
    # Snowflake gives each step's share of the time as a fraction of 1 (older answers as a percent).
    if sum(s["share"] for s in steps) <= 1.0001:
        for s in steps:
            s["share"] *= 100
    for s in steps:
        s["share"] = round(min(max(s["share"], 0.0), 100.0))
    steps.sort(key=lambda s: -s["share"])
    tiles = [{"label": "Total", "seconds": seconds} if seconds is not None else None,
             {"label": "Bytes scanned", "bytes": scanned_bytes},
             {"label": "Partitions read", "text": f"{parts_read:,} of {parts_total:,}"} if parts_total else None,
             {"label": "Spilled", "bytes": spilled} if spilled else {"label": "Spilled", "text": "None"}]
    match = _ACCOUNT.fullmatch(str(connection.get("account") or ""))
    link = (f"https://app.snowflake.com/{match.group(1).lower()}/{match.group(2).lower()}/#/compute/history/queries/"
            f"{query_id}/detail") if match else ""
    return {"schema": SCHEMA, "platform": "snowflake", "statement": query_id, "tiles": [t for t in tiles if t],
            "steps": steps, "more_steps": len(rows) > MAX_STEPS, "facts": [],
            "source": f"Read with GET_QUERY_OPERATOR_STATS, one more SELECT on {warehouse}, when you opened this tab",
            "link": link, "link_label": "Open the full profile in Snowflake"}


def databricks_profile(client: Any, host: str, statement_id: str) -> dict[str, Any]:
    """The run's totals from Databricks query history (a GET request that uses no compute)."""
    statement_id = checked_id(statement_id)
    try:
        reply = client.get("/api/2.0/sql/history/queries",
                           {"filter_by.statement_ids": statement_id, "include_metrics": "true", "max_results": "1"})
    except Exception as exc:  # noqa: BLE001 - Databricks' own words, without a token, under ours
        text = redact.secrets(str(exc))
        if re.search(r"permission|forbidden|not authorized|403", text, re.IGNORECASE):
            raise ProfileUnavailable("Databricks didn't let this sign-in read the query's history. To see it, you "
                                     "need CAN VIEW on the SQL warehouse or must own the query. The results are "
                                     "unaffected.") from None
        raise ProfileUnavailable(f"Databricks didn't give this run's profile: {text[:_ERROR_MAX]}") from None
    found = [q for q in (reply.get("res") or []) if isinstance(q, dict)
             and str(q.get("query_id") or q.get("statement_id") or "") == statement_id]
    if not found:
        raise ProfileUnavailable("Databricks hasn't listed this query in its history yet. A query that just "
                                 "finished can take a few seconds to show up. Try again.")
    m = _sub(found[0], "metrics")

    def ms(key: str) -> float | None:
        value = m.get(key)
        return None if value is None else _num(value) / 1000

    start = _num(m.get("provisioning_queue_start_timestamp") or m.get("overloading_queue_start_timestamp"))
    compile_start = _num(m.get("query_compilation_start_timestamp"))
    waiting = max(0.0, (compile_start - start) / 1000) if start and compile_start else 0.0
    tiles: list[dict[str, Any]] = [{"label": "Total", "seconds": ms("total_time_ms")},
             {"label": "Waiting for compute", "seconds": waiting},
             {"label": "Optimizing", "seconds": ms("compilation_time_ms")},
             {"label": "Executing", "seconds": ms("execution_time_ms")},
             {"label": "Rows read", "count": _int(m.get("rows_read_count"))},
             {"label": "Bytes read", "bytes": _int(m.get("read_bytes"))}]
    files, pruned = _int(m.get("read_files_count")), _int(m.get("pruned_files_count"))
    spill = _int(m.get("spill_to_disk_bytes")) or 0
    photon, task = _num(m.get("photon_total_time_ms")), _num(m.get("task_total_time_ms"))
    facts: list[dict[str, Any] | None] = [{"label": "Files read", "text": f"{files:,}" + (f" (pruned {pruned:,})" if pruned else "")} if files is not None else None,
             {"label": "Spilled to disk", "bytes": spill} if spill else {"label": "Spilled to disk", "text": "None"},
             {"label": "Photon", "text": f"{round(100 * photon / task)}% of task time"} if task else None,
             {"label": "From result cache", "text": "Yes" if m.get("result_from_cache") else "No"}]
    host = str(host or "").rstrip("/")
    link = f"{host}/sql/history?queryId={statement_id}" if host.startswith("https://") else ""
    return {"schema": SCHEMA, "platform": "databricks", "statement": statement_id,
            "tiles": [t for t in tiles if t.get("seconds") is not None or t.get("count") is not None or t.get("bytes") is not None],
            "steps": [], "more_steps": False, "facts": [f for f in facts if f],
            "source": "Read from Databricks query history (a GET request that uses no compute)",
            "link": link, "link_label": "Open the query profile in Databricks"}
