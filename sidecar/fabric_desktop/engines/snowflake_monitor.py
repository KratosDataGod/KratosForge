"""Monitor > Snowflake > Tasks, Dynamic tables and Loads (Preview), from the approved mockup
ux/platform-parity-next screen 2.

The lists come from SHOW TASKS and SHOW DYNAMIC TABLES as the connection's role, with no warehouse: nothing
resumes and no warehouse credits are used. Their histories are each one SELECT on a table function of the
connection database's INFORMATION_SCHEMA, run on the connection's warehouse, so they need an authorization
(the person's confirm, or a policy that allows the Snowflake SQL engine), as query history does:

    TASK_HISTORY                    the runs of the last ``hours``
    DYNAMIC_TABLE_REFRESH_HISTORY   the refreshes of the last ``hours``
    COPY_HISTORY                    COPY INTO and Snowpipe loads into one table

Read only: nothing here runs, resumes, suspends or refreshes a task or a dynamic table, and no task's
or table's SQL text is read."""

from __future__ import annotations

import re
from typing import Any

from .. import redact

from .authorization import require
from .contract import Unsupported
from .snowflake_auth import provider_for
from .snowflake_history import _FETCH, _sf_secrets, _untailed, _when
from .snowflake_objects import read_rows
from .snowflake_remote import Client, _ident, _literal
from .snowflake_warehouse import SNOWFLAKE_SQL, target_for

SCHEMA = 1
HOURS = 24
MAX_HOURS = 7 * 24 - 1   # the functions keep 7 days; an hour's margin
MAX_ITEMS = 1000
STATEMENT_SECONDS = 60
_TEXT = 300
_ERROR = 1000   # characters of an error shown, after redaction

_TASK_RUNS = ("SELECT name, database_name, schema_name, state, error_code, LEFT(error_message, {fetch}) AS error_message, "
              "scheduled_time, query_start_time, completed_time "
              "FROM TABLE(INFORMATION_SCHEMA.TASK_HISTORY("
              "SCHEDULED_TIME_RANGE_START => DATEADD('hour', -{hours}, CURRENT_TIMESTAMP()), RESULT_LIMIT => {limit})) "
              "ORDER BY scheduled_time DESC")
_REFRESHES = ("SELECT name, database_name, schema_name, state, state_code, LEFT(state_message, {fetch}) AS state_message, "
              "data_timestamp, refresh_start_time, refresh_end_time "
              "FROM TABLE(INFORMATION_SCHEMA.DYNAMIC_TABLE_REFRESH_HISTORY("
              "DATA_TIMESTAMP_START => DATEADD('hour', -{hours}, CURRENT_TIMESTAMP()), RESULT_LIMIT => {limit})) "
              "ORDER BY data_timestamp DESC")
_LOADS = ("SELECT file_name, last_load_time, row_count, row_parsed, error_count, status, "
          "LEFT(first_error_message, {fetch}) AS first_error_message, first_error_line_number, first_error_column_name "
          "FROM TABLE(INFORMATION_SCHEMA.COPY_HISTORY(TABLE_NAME => {table}, "
          "START_TIME => DATEADD('hour', -{hours}, CURRENT_TIMESTAMP()))) "
          "ORDER BY last_load_time DESC LIMIT {limit}")
# A table as the person types it: DB.SCHEMA.TABLE, each part a plain name or a double-quoted one.
_PART = r'(?:[A-Za-z_][A-Za-z0-9_$]*|"(?:[^"]|"")+")'
_TABLE = re.compile(rf"^\s*({_PART})\.({_PART})\.({_PART})\s*$")


def _text(value: Any, limit: int = _TEXT) -> str:
    return str(value if value is not None else "").strip()[:limit]


def _count(value: Any) -> int | None:
    text = _text(value, 24)
    return int(text) if text.lstrip("-").isdigit() else None


def _error(value: Any) -> str:
    """Snowflake's error text as one line, credentials removed before the cut (as query history's are)."""
    return redact.one_line(_sf_secrets(_untailed(value)), _ERROR) if value else ""


def _hours(hours: Any) -> int:
    if isinstance(hours, bool) or not isinstance(hours, int) or not 1 <= hours <= MAX_HOURS:
        raise ValueError(f"The time window is 1 to {MAX_HOURS} hours.")
    return hours


def _names(value: Any) -> list[str]:
    """SHOW TASKS' predecessors: a JSON-like list of quoted, fully qualified names."""
    text = _text(value, 4000)
    return [m.replace('\\"', '"') for m in re.findall(r'"((?:[^"\\]|\\.)*)"', text)][:100] if text.startswith("[") else []


def _by_name(item: dict[str, Any]) -> tuple[str, str, str]:
    return (str(item["database"]).upper(), str(item["schema"]).upper(), str(item["name"]).upper())


def tasks(conn: dict[str, Any], client: Any) -> dict[str, Any]:
    """Every task the role sees (SHOW TASKS IN ACCOUNT, no warehouse), sorted by name. Never its SQL."""
    found = read_rows(client, client.statement("SHOW TASKS IN ACCOUNT", role=str(conn.get("role") or "")), MAX_ITEMS + 1)
    items = [{"database": _text(r.get("database_name"), 255), "schema": _text(r.get("schema_name"), 255),
              "name": _text(r.get("name"), 255), "schedule": _text(r.get("schedule")),
              "state": _text(r.get("state"), 30).lower(), "warehouse": _text(r.get("warehouse"), 255),
              "after": _names(r.get("predecessors")), "owner": _text(r.get("owner"), 255)}
             for r in found if r.get("name")]
    items.sort(key=_by_name)
    return {"schema": SCHEMA, "role": str(conn.get("role") or ""), "items": items[:MAX_ITEMS], "more": len(items) > MAX_ITEMS}


def dynamic_tables(conn: dict[str, Any], client: Any) -> dict[str, Any]:
    """Every dynamic table the role sees (SHOW DYNAMIC TABLES IN ACCOUNT, no warehouse). Never its query."""
    found = read_rows(client, client.statement("SHOW DYNAMIC TABLES IN ACCOUNT", role=str(conn.get("role") or "")), MAX_ITEMS + 1)
    items = [{"database": _text(r.get("database_name"), 255), "schema": _text(r.get("schema_name"), 255),
              "name": _text(r.get("name"), 255), "target_lag": _text(r.get("target_lag"), 60),
              "refresh_mode": _text(r.get("refresh_mode"), 30).capitalize(),
              "scheduling_state": _text(r.get("scheduling_state"), 30).lower(),
              "warehouse": _text(r.get("warehouse"), 255), "data_timestamp": _when(r.get("data_timestamp")),
              "rows": _count(r.get("rows")), "owner": _text(r.get("owner"), 255)}
             for r in found if r.get("name")]
    items.sort(key=_by_name)
    return {"schema": SCHEMA, "role": str(conn.get("role") or ""), "items": items[:MAX_ITEMS], "more": len(items) > MAX_ITEMS}


def _on_warehouse(conn: dict[str, Any], authorization: Any, what: str) -> tuple[str, str]:
    warehouse = str(conn.get("warehouse") or "")
    if not warehouse:
        raise Unsupported(f"{what} runs on a warehouse, and this connection has none. "
                          "Pick a warehouse for this Snowflake connection in Settings > Connections.")
    require(SNOWFLAKE_SQL, target_for(conn, warehouse), authorization)
    database = str(conn.get("database") or "")
    if not database:
        raise Unsupported(f"{what} is read through a database's INFORMATION_SCHEMA, and this connection sets none. "
                          "Set a database for this Snowflake connection in Settings > Connections.")
    return warehouse, database


def _select(conn: dict[str, Any], client: Any, sql: str, warehouse: str, database: str) -> list[dict[str, Any]]:
    answer = client.statement(sql, role=str(conn.get("role") or ""), database=database, warehouse=warehouse,
                              timeout=STATEMENT_SECONDS, max_wait=STATEMENT_SECONDS + 30)
    return read_rows(client, answer, MAX_ITEMS)


def task_runs(conn: dict[str, Any], authorization: Any, client: Any | None = None, hours: int = HOURS) -> dict[str, Any]:
    hours = _hours(hours)
    warehouse, database = _on_warehouse(conn, authorization, "Task run history")
    client = client or Client(provider_for(conn))
    found = _select(conn, client, _TASK_RUNS.format(fetch=_FETCH, hours=hours, limit=MAX_ITEMS), warehouse, database)
    runs = [{"database": _text(r.get("database_name"), 255), "schema": _text(r.get("schema_name"), 255),
             "name": _text(r.get("name"), 255), "state": _text(r.get("state"), 40).lower(),
             "error_code": _text(r.get("error_code"), 20), "error": _error(r.get("error_message")),
             "scheduled": _when(r.get("scheduled_time")), "started": _when(r.get("query_start_time")),
             "completed": _when(r.get("completed_time"))} for r in found]
    return {"schema": SCHEMA, "warehouse": warehouse, "hours": hours, "runs": runs}


def refreshes(conn: dict[str, Any], authorization: Any, client: Any | None = None, hours: int = HOURS) -> dict[str, Any]:
    hours = _hours(hours)
    warehouse, database = _on_warehouse(conn, authorization, "Refresh history")
    client = client or Client(provider_for(conn))
    found = _select(conn, client, _REFRESHES.format(fetch=_FETCH, hours=hours, limit=MAX_ITEMS), warehouse, database)
    runs = [{"database": _text(r.get("database_name"), 255), "schema": _text(r.get("schema_name"), 255),
             "name": _text(r.get("name"), 255), "state": _text(r.get("state"), 40).lower(),
             "error_code": _text(r.get("state_code"), 40), "error": _error(r.get("state_message")),
             "data_timestamp": _when(r.get("data_timestamp")), "started": _when(r.get("refresh_start_time")),
             "completed": _when(r.get("refresh_end_time"))} for r in found]
    return {"schema": SCHEMA, "warehouse": warehouse, "hours": hours, "runs": runs}


def table_literal(table: str) -> str:
    """'DB.SCHEMA.TABLE' as COPY_HISTORY's TABLE_NAME string: each part as Snowflake names it (a plain
    name upper case, a quoted one as written), quoted and escaped. ValueError for anything else."""
    m = _TABLE.match(str(table or ""))
    if not m:
        raise ValueError("Name the table as DATABASE.SCHEMA.TABLE (quote a part with double quotes if it needs them).")
    parts = [p[1:-1].replace('""', '"') if p.startswith('"') else p.upper() for p in m.groups()]
    return _literal(".".join(_ident(p) for p in parts))


def loads(conn: dict[str, Any], authorization: Any, table: str, client: Any | None = None,
          hours: int = HOURS) -> dict[str, Any]:
    hours = _hours(hours)
    literal = table_literal(table)
    warehouse, database = _on_warehouse(conn, authorization, "Load history")
    client = client or Client(provider_for(conn))
    found = _select(conn, client, _LOADS.format(fetch=_FETCH, table=literal, hours=hours, limit=MAX_ITEMS), warehouse, database)
    files = [{"file": _text(r.get("file_name"), 1024), "loaded": _when(r.get("last_load_time")),
              "rows": _count(r.get("row_count")), "parsed": _count(r.get("row_parsed")), "errors": _count(r.get("error_count")),
              "status": _text(r.get("status"), 40), "error": _error(r.get("first_error_message")),
              "error_line": _count(r.get("first_error_line_number")), "error_column": _text(r.get("first_error_column_name"), 255)}
             for r in found]
    return {"schema": SCHEMA, "warehouse": warehouse, "hours": hours, "table": str(table).strip(), "files": files}
