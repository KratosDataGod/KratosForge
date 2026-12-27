"""Lineage that Unity Catalog or Snowflake recorded, joined to a project's own (WR-1140, PB-148).

An entity whose source is a copy of a platform table says so in its file::

    [source]
    table = "abfss://.../Tables/orders"
    mirrors = "databricks:main.sales.orders"     # or "snowflake:SALES_DB.PUBLIC.ORDERS"

Then the steps back from one of its source columns can carry on past the project, into the platform, from
what the platform itself recorded:

* Unity Catalog's lineage API, read with GET only (``/api/2.0/lineage-tracking/column-lineage``), and
* Snowflake's ``SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY`` view, read with one SELECT per hop.

Nothing here signs in or sends anything. Each reader takes the transport it calls (``get`` for Unity
Catalog, ``run`` for Snowflake), so tests pass fakes, and the app's own clients are wired in only after the
product owner's go for a live read. A Snowflake read is a query, so it runs on a warehouse and uses
credits; it needs its own go. Reading changes nothing on either platform.

What a read finds is kept on this PC, next to the project's local tables
(``<local data>/external_lineage/<platform>.json``), never in the project's files: it is what one person's
sign-in could see at one time, not part of the project. Lineage shows each platform step with the platform
it came from and when it was read. A snapshot file is read back as untrusted: anything that isn't the
shape written here is skipped, and the file and each list are capped.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from collections import deque
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..engines.databricks_catalog import BadName, FullName, split_name
from ..redact import describe

_log = logging.getLogger(__name__)

PLATFORMS = {"databricks": "Unity Catalog lineage", "snowflake": "Snowflake access history"}
SNAPSHOT_VERSION = 1
COLUMN_LINEAGE = "/api/2.0/lineage-tracking/column-lineage"
MAX_HOPS = 5           # steps back into a platform from the column a project copies
MAX_CALLS = 200        # Unity Catalog requests in one read
MAX_OBJECTS = 50       # Snowflake objects asked about in one query
MAX_EDGES = 10_000     # edges kept in, or read back from, one snapshot
MAX_SNAPSHOT_BYTES = 8 * 1024 * 1024
DAYS = 30
MAX_DAYS = 365         # ACCESS_HISTORY keeps a year
_SF_PART = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]{0,254}$")  # an unquoted Snowflake identifier
_NAME_MAX = 255


class ExternalLineageError(ValueError):
    """A platform object, answer or snapshot that can't be used. Nothing was sent or kept."""


# ---------- naming the platform object ----------

def parse_object(value: Any) -> tuple[str, str]:
    """``"databricks:cat.sch.tbl"`` or ``"snowflake:DB.SCH.TBL"`` as (platform, dotted name), each part checked.
    Unity Catalog names keep their case; Snowflake names are unquoted identifiers, upper-cased as Snowflake
    keeps them. ExternalLineageError says what to change."""
    if not isinstance(value, str) or ":" not in value:
        raise ExternalLineageError('mirrors needs a platform and a table. Write it like "databricks:main.sales.orders" '
                                   'or "snowflake:SALES_DB.PUBLIC.ORDERS".')
    platform, _, name = value.partition(":")
    platform = platform.strip().lower()
    if platform not in PLATFORMS:
        raise ExternalLineageError(f'mirrors starts with {platform[:40]!r}. Start it with "databricks:" or "snowflake:".')
    name = name.strip()
    if platform == "databricks":
        try:
            parts = split_name(name)
            if len(parts) != 3:
                raise BadName("")
            return platform, FullName(*parts).dotted
        except BadName as exc:
            raise ExternalLineageError(f"mirrors names {name[:120]!r}, which isn't a Unity Catalog table name. "
                                       f"Write it as catalog.schema.table. {describe(exc)}".rstrip()) from None
    parts = name.split(".")
    if len(parts) != 3 or not all(_SF_PART.match(p) for p in parts):
        raise ExternalLineageError(f"mirrors names {name[:120]!r}, which isn't a Snowflake table name KratosForge can read. "
                                   "Write it as DATABASE.SCHEMA.TABLE, with plain (unquoted) names.")
    return platform, ".".join(p.upper() for p in parts)


def mirror(spec: dict[str, Any]) -> tuple[str, str] | None:
    """The platform object an entity's ``[source] mirrors`` names, or None when it names none or can't be read
    (the save gate reports that)."""
    value = (spec.get("source") or {}).get("mirrors") if isinstance(spec.get("source"), dict) else None
    if value is None:
        return None
    try:
        return parse_object(value)
    except ExternalLineageError:
        return None


def mirror_problems(spec: dict[str, Any]) -> list[str]:
    """What the save gate says about ``[source] mirrors``: nothing when it's absent or reads."""
    src = spec.get("source")
    if not isinstance(src, dict) or "mirrors" not in src:
        return []
    try:
        parse_object(src["mirrors"])
    except ExternalLineageError as exc:
        return [str(exc)]
    if not any(k in src for k in ("files", "landing", "table", "link")):
        return [("mirrors names the platform table this entity's source copies, so it goes with a source "
                 "(files, landing, table or link), not with entities it reads")]
    return []


# ---------- edges ----------

def _edge(platform: str, obj: str, column: str, from_obj: str, from_column: str) -> dict[str, str]:
    return {"platform": platform, "object": obj, "column": column, "from_object": from_obj, "from_column": from_column}


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and 0 < len(value) <= _NAME_MAX and value.isprintable() else None


def read_unity(get: Callable[[str, dict[str, str]], Any], wanted: dict[str, Iterable[str]], *,
               max_hops: int = MAX_HOPS, max_calls: int = MAX_CALLS) -> dict[str, Any]:
    """Column lineage Unity Catalog recorded upstream of each ``{table: [columns]}``, walked up to ``max_hops``
    steps back, with at most ``max_calls`` GETs. ``get(path, params)`` returns the API's JSON object; it is the
    only thing that touches the network. Returns {"edges": [...], "cut": bool}; ``cut`` says a limit stopped
    the walk, so the picture is partial."""
    edges: set[tuple[str, str, str, str]] = set()
    seen: set[tuple[str, str]] = set()
    frontier = [(parse_object(f"databricks:{t}")[1], c) for t, cols in wanted.items() for c in cols]
    calls = 0
    cut = False
    for _hop in range(max_hops):
        nxt: list[tuple[str, str]] = []
        for table, column in frontier:
            if (table, column) in seen:
                continue
            if calls >= max_calls:
                cut = True
                break
            seen.add((table, column))
            calls += 1
            answer = get(COLUMN_LINEAGE, {"table_name": table, "column_name": column})
            ups = answer.get("upstream_cols") if isinstance(answer, dict) else None
            for up in ups if isinstance(ups, list) else []:
                if not isinstance(up, dict):
                    continue
                cat, sch, tbl, col = (_text(up.get(k)) for k in ("catalog_name", "schema_name", "table_name", "name"))
                if not (cat and sch and tbl and col):
                    continue
                try:
                    src = FullName(cat, sch, tbl).dotted
                except BadName:
                    continue
                edges.add((table, column, src, col))
                nxt.append((src, col))
        if cut:
            break
        frontier = [f for f in nxt if f not in seen]
        if not frontier:
            break
    else:
        cut = bool(frontier)  # the hops ran out with more to follow
    return {"edges": [_edge("databricks", *e) for e in sorted(edges)][:MAX_EDGES], "cut": cut or len(edges) > MAX_EDGES}


_SF_SQL = """SELECT DISTINCT
  t.value:"objectName"::string AS target_object,
  c.value:"columnName"::string AS target_column,
  s.value:"objectName"::string AS source_object,
  s.value:"columnName"::string AS source_column
FROM SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY ah,
  LATERAL FLATTEN(input => ah.objects_modified) t,
  LATERAL FLATTEN(input => t.value:"columns") c,
  LATERAL FLATTEN(input => c.value:"directSources") s
WHERE ah.query_start_time >= DATEADD('day', -?, CURRENT_TIMESTAMP())
  AND UPPER(t.value:"objectName"::string) IN ({marks})"""


def snowflake_sql(objects: list[str], days: int) -> tuple[str, list[Any]]:
    """The SELECT that reads which columns fed each of ``objects`` in the last ``days`` days, and its binds.
    Names and the day count are bound (``?``), never written into the text."""
    if not objects or len(objects) > MAX_OBJECTS:
        raise ExternalLineageError(f"Ask about 1 to {MAX_OBJECTS} Snowflake tables at a time")
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= MAX_DAYS:
        raise ExternalLineageError(f"Read 1 to {MAX_DAYS} days of access history")
    for o in objects:
        parse_object(f"snowflake:{o}")
    return _SF_SQL.format(marks=", ".join("?" for _ in objects)), [days, *(o.upper() for o in objects)]


def read_snowflake(run: Callable[[str, list[Any]], Any], wanted: dict[str, Iterable[str]], *, days: int = DAYS,
                   max_hops: int = MAX_HOPS) -> dict[str, Any]:
    """Column lineage Snowflake's access history recorded upstream of each ``{table: [columns]}``, one SELECT per
    hop, up to ``max_hops`` hops. ``run(sql, binds)`` returns rows as dicts keyed by lower-case column name; it
    is the only thing that touches the network, and each call uses warehouse credits. Returns
    {"edges": [...], "cut": bool}."""
    want = {parse_object(f"snowflake:{t}")[1]: {c.upper() for c in cols} for t, cols in wanted.items()}
    edges: set[tuple[str, str, str, str]] = set()
    asked: set[str] = set()
    cols_wanted = {o: set(c) for o, c in want.items()}
    frontier = sorted(want)
    cut = False
    for _hop in range(max_hops):
        frontier = [o for o in frontier if o not in asked]
        if not frontier:
            break
        if len(frontier) > MAX_OBJECTS:
            frontier, cut = frontier[:MAX_OBJECTS], True
        asked |= set(frontier)
        sql, binds = snowflake_sql(frontier, days)
        found: set[str] = set()
        for row in run(sql, binds) or []:
            if not isinstance(row, dict):
                continue
            vals = [_text(row.get(k)) for k in ("target_object", "target_column", "source_object", "source_column")]
            if None in vals:
                continue
            obj, col, src, src_col = (v.upper() for v in vals)  # type: ignore[union-attr]
            if col not in cols_wanted.get(obj, set()):
                continue
            try:
                src = parse_object(f"snowflake:{src}")[1]
            except ExternalLineageError:
                continue  # a quoted or stage name: not a table this walk can follow
            edges.add((obj, col, src, src_col))
            cols_wanted.setdefault(src, set()).add(src_col)
            found.add(src)
        frontier = sorted(found)
    else:
        cut = cut or any(o not in asked for o in frontier)
    return {"edges": [_edge("snowflake", *e) for e in sorted(edges)][:MAX_EDGES], "cut": cut or len(edges) > MAX_EDGES}


# ---------- the snapshot on this PC ----------

def snapshot_path(project: Any, platform: str) -> Path:
    if platform not in PLATFORMS:
        raise ExternalLineageError(f"No platform {platform[:40]!r}")
    return Path(project.local_data) / "external_lineage" / f"{platform}.json"


def save_snapshot(project: Any, platform: str, read: dict[str, Any], *, now: datetime | None = None) -> Path:
    """Keep what one read found, replacing the last one for that platform. Written to a new file and moved
    into place, so a reader never sees half of one."""
    path = snapshot_path(project, platform)
    edges = [e for e in read.get("edges", []) if e.get("platform") == platform][:MAX_EDGES]
    body = {"version": SNAPSHOT_VERSION, "platform": platform,
            "read_at": (now or datetime.now(timezone.utc)).replace(microsecond=0).isoformat(),
            "cut": bool(read.get("cut")), "edges": edges}
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{platform}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(body, f, indent=1)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


def load_snapshot(project: Any, platform: str) -> dict[str, Any] | None:
    """The last read kept for ``platform``, or None when there is none or it can't be used. Read as untrusted:
    every edge must be four short printable names of this platform, or it's skipped."""
    path = snapshot_path(project, platform)
    try:
        if not path.is_file() or path.stat().st_size > MAX_SNAPSHOT_BYTES:
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:  # RecursionError: JSON nested too deep to read
        _log.info("Couldn't read the %s lineage snapshot: %s", platform, describe(exc))
        return None
    if not isinstance(raw, dict) or raw.get("version") != SNAPSHOT_VERSION or raw.get("platform") != platform:
        return None
    read_at = _text(raw.get("read_at"))
    edges = []
    for e in raw.get("edges", [])[:MAX_EDGES] if isinstance(raw.get("edges"), list) else []:
        if not isinstance(e, dict) or e.get("platform") != platform:
            continue
        vals = [_text(e.get(k)) for k in ("object", "column", "from_object", "from_column")]
        if None not in vals:
            edges.append(_edge(platform, *vals))  # type: ignore[arg-type]
    return {"platform": platform, "read_at": read_at or "", "cut": raw.get("cut") is True, "edges": edges}


# ---------- joining to the project's lineage ----------

def _same(platform: str, a: str, b: str) -> bool:
    return a.upper() == b.upper() if platform == "snowflake" else a == b


def snapshot_loader() -> Callable[[Any, str], dict[str, Any] | None]:
    """``load_snapshot`` that reads each platform's snapshot once, for one lineage answer that asks for it
    several times (one source column after another)."""
    seen: dict[str, dict[str, Any] | None] = {}

    def load(project: Any, platform: str) -> dict[str, Any] | None:
        if platform not in seen:
            seen[platform] = load_snapshot(project, platform)
        return seen[platform]
    return load


def platform_steps(project: Any, spec: dict[str, Any], column: str, *,
                   load: Callable[[Any, str], dict[str, Any] | None] = load_snapshot) -> list[dict[str, Any]]:
    """The steps back into the platform from ``column`` of the table ``spec``'s source mirrors, nearest first,
    each once, from the last snapshot. Empty when the entity mirrors nothing or no read is kept."""
    found = mirror(spec)
    if found is None:
        return []
    platform, obj = found
    snap = load(project, platform)
    if not snap:
        return []
    by_target: dict[tuple[str, str], list[dict[str, str]]] = {}
    for e in snap["edges"]:
        key = (e["object"].upper(), e["column"].upper()) if platform == "snowflake" else (e["object"], e["column"])
        by_target.setdefault(key, []).append(e)
    norm = (lambda o, c: (o.upper(), c.upper())) if platform == "snowflake" else (lambda o, c: (o, c))
    note = f"Recorded by {PLATFORMS[platform]}, read {snap['read_at'] or 'at an unknown time'}"
    if snap["cut"]:
        note += "; that read stopped at a limit, so there may be more"
    steps: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    todo = deque([norm(obj, column)])
    while todo and len(steps) < MAX_EDGES:
        key = todo.popleft()
        if key in seen:
            continue
        seen.add(key)
        ups = by_target.get(key, [])
        if not ups:
            continue
        steps.append({"entity": ups[0]["object"], "column": ups[0]["column"], "how": "platform", "platform": platform,
                      "label": "recorded", "inputs": [{"origin": platform, "value": u["from_object"],
                                                       "column": u["from_column"]} for u in ups],
                      "note": note})
        todo.extend(norm(u["from_object"], u["from_column"]) for u in ups)
    return steps
