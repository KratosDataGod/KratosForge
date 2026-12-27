"""Unity Catalog browser, engine side (Preview; tested against fakes, not a live workspace).

DBX-002. Workspaces > Databricks > Catalog (Preview) shows it. Every request is a GET on the Unity Catalog API
the SQL engine already reads (databricks_sql.DatabricksSqlSession.catalog), so nothing here starts a
warehouse or a cluster, changes an object, or bills DBUs:

    GET /api/2.1/unity-catalog/catalogs                                 catalogs you can see
    GET /api/2.1/unity-catalog/schemas?catalog_name=                    schemas in a catalog
    GET /api/2.1/unity-catalog/tables?catalog_name=&schema_name=        tables and views (table_type)
    GET /api/2.1/unity-catalog/tables/{full_name}                       one table's columns
    GET /api/2.1/unity-catalog/volumes?catalog_name=&schema_name=       volumes in a schema
    GET /api/2.1/unity-catalog/volumes/{full_name}                      one volume's owner and path
    GET /api/2.0/fs/directories/Volumes/{catalog}/{schema}/{volume}     the files at a volume's top

Requests go through databricks_sql.Client.get, so they carry its sign-in, its retries
(retrying.send_remote) and its refusal messages, which never quote a token. Client.list stops
silently at its own limit, so lists here page themselves with ``max_results`` and ``page_token`` up to
``cap`` items, and a list cut there says so. paging.Pages stops a next-page token sent twice.

Names. A name a caller passes in (a catalog, a schema, a table's full name) is checked against Unity
Catalog's naming rules before anything is sent, and each part is percent-encoded on its own in a URL
path, so a name can never add a path segment or a query. ``FullName.sql`` quotes each part in
backticks, a backtick inside doubled, as Databricks SQL reads a delimited name.

Here and there. ``main.default.t`` in a Databricks session names the workspace's table. On this PC the
same text names a local table (or nothing), never the workspace's. Every row this module lists carries
``where: "workspace"`` and the workspace host in its ``key``, and ``relation`` states the two places
side by side, so a listing is never mistaken for, merged with, or cached as a local object.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import quote

from ..paging import Pages, PagingError
from .databricks_auth import DatabricksAuthError
from .databricks_discovery import OddReply, _object, _text
from .databricks_sql import Client, DatabricksError

SCHEMA = "databricks-catalog@1"
UC = "/api/2.1/unity-catalog"
CATALOGS = f"{UC}/catalogs"
SCHEMAS = f"{UC}/schemas"
TABLES = f"{UC}/tables"
VOLUMES = f"{UC}/volumes"
DIRECTORIES = "/api/2.0/fs/directories"
FILES_CAP = 200   # entries shown at a volume's top; more is reported as cut
LIST_CAP = 1000   # items read per list, across pages; more is reported as cut, never hidden
# The largest page each list API documents (max_results). The page asked for is the smaller of this and the cap.
PAGE_MAX = {CATALOGS: 1000, SCHEMAS: 1000, TABLES: 50, VOLUMES: 10_000}

# A Databricks session's catalog and schema when the connection names none: the names a one- or
# two-part name is completed with, here as in the SQL engine's session.
SESSION_CATALOG = "main"
SESSION_SCHEMA = "default"

WORKSPACE = "workspace"
THIS_PC = "this_pc"

# table_type values (Tables API). A view is read through its definition, a table holds data.
VIEW_TYPES = frozenset({"VIEW", "MATERIALIZED_VIEW", "METRIC_VIEW"})
TABLE_TYPES = frozenset({"MANAGED", "EXTERNAL", "STREAMING_TABLE", "MANAGED_SHALLOW_CLONE",
                         "EXTERNAL_SHALLOW_CLONE", "FOREIGN"})

NAME_MAX = 255
_NOT_IN_NAMES = frozenset({".", " ", "/", "\x7f", *(chr(c) for c in range(0x20))})


class BadName(ValueError):
    """A name that Unity Catalog can't hold, or that isn't one, two or three parts. Nothing was sent."""


def check_part(part: Any, what: str) -> str:
    """``part`` as one Unity Catalog name, or BadName with what to change."""
    if not isinstance(part, str) or not part:
        raise BadName(f"The {what} name is empty. Give a {what} name.")
    if len(part) > NAME_MAX:
        raise BadName(f"The {what} name is longer than {NAME_MAX} characters, which Unity Catalog doesn't allow. "
                      "Check the name.")
    if any(c in _NOT_IN_NAMES for c in part):
        raise BadName(f"The {what} name {_text(part)!r} has a period, a space, a slash or a control character, "
                      "which Unity Catalog doesn't allow in a name, even in backticks. Check the name.")
    return part


def quote_part(part: str) -> str:
    """One name as Databricks SQL reads it in backticks, a backtick inside doubled."""
    return "`" + part.replace("`", "``") + "`"


def split_name(text: str) -> list[str]:
    """``text`` split at its dots as Databricks SQL reads a multi-part name. A part in backticks is one
    name, and two backticks inside one stand for a backtick."""
    if not isinstance(text, str):
        raise BadName("A name is text, like main.default.orders. Give the name as text.")
    parts: list[str] = []
    part: list[str] = []
    quoted = False
    i = 0
    while i < len(text):
        c = text[i]
        if c == "`" and quoted and text[i + 1:i + 2] == "`":
            part.append("`")
            i += 2
            continue
        if c == "`":
            quoted = not quoted
        elif c == "." and not quoted:
            parts.append("".join(part))
            part = []
        else:
            part.append(c)
        i += 1
    if quoted:
        raise BadName(f"{_text(text)!r} has a backtick that isn't closed. Close it, or leave the backticks out.")
    return [*parts, "".join(part)]


@dataclass(frozen=True)
class FullName:
    """A checked three-part name (catalog.schema.name)."""

    catalog: str
    schema: str
    name: str

    def __post_init__(self) -> None:
        check_part(self.catalog, "catalog")
        check_part(self.schema, "schema")
        check_part(self.name, "table")

    @property
    def dotted(self) -> str:
        """The API's full_name (its parts can't hold a dot, so this reads back unambiguously)."""
        return f"{self.catalog}.{self.schema}.{self.name}"

    @property
    def sql(self) -> str:
        return ".".join(quote_part(p) for p in (self.catalog, self.schema, self.name))

    @property
    def path(self) -> str:
        """The full name for a URL path: each part percent-encoded on its own, joined by dots."""
        return ".".join(quote(p, safe="") for p in (self.catalog, self.schema, self.name))


def parse(text: str, catalog: str = SESSION_CATALOG, schema: str = SESSION_SCHEMA) -> FullName:
    """A one-, two- or three-part name, completed with the session's ``catalog`` and ``schema`` as a
    Databricks session completes it. BadName when it can't be a Unity Catalog name."""
    parts = split_name(text)
    if len(parts) > 3:
        raise BadName(f"{_text(text)!r} has more than three parts. Name a table as catalog.schema.table, and put "
                      "backticks around a part only to quote it.")
    if len(parts) == 1:
        parts = [catalog, schema, *parts]
    elif len(parts) == 2:
        parts = [catalog, *parts]
    return FullName(*parts)


def key(where: str, full_name: str, host: str = "") -> str:
    """A cache or selection key that can't be the same for the workspace's object and this PC's."""
    if where == WORKSPACE and host:
        return f"{WORKSPACE}|{host}|{full_name}"
    if where == THIS_PC and not host:
        return f"{THIS_PC}|{full_name}"
    raise ValueError("where is workspace (with its host) or this_pc (with no host)")


def relation(text: str, host: str, catalog: str = SESSION_CATALOG, schema: str = SESSION_SCHEMA) -> dict[str, Any]:
    """How a name in a Databricks session relates to the same text on this PC. They are two objects,
    never one: nothing here reads, copies or resolves the workspace's table into the local one."""
    full = parse(text, catalog, schema)
    return {
        "name": full.dotted, "sql": full.sql, "same_object": False,
        "workspace": {"where": WORKSPACE, "host": host, "key": key(WORKSPACE, full.dotted, host),
                      "meaning": f"The table or view {full.dotted} in the Unity Catalog of {host}."},
        "this_pc": {"where": THIS_PC, "host": "", "key": key(THIS_PC, full.dotted),
                    "meaning": (f"On this PC, {full.dotted} names a local table or nothing, never the workspace's "
                                "table. There is no Unity Catalog on this PC. Run the cell on the SQL warehouse to "
                                "read the workspace's table.")},
    }


def table_kind(table_type: str) -> str:
    """``view``, ``table``, or ``unknown`` for a table_type this version doesn't know (never guessed)."""
    if table_type in VIEW_TYPES:
        return "view"
    if table_type in TABLE_TYPES:
        return "table"
    return "unknown"


class Browser:
    """``client`` is databricks_sql.Client (tests pass one over a fake HTTP session). Only reads."""

    def __init__(self, client: Client, cap: int = LIST_CAP):
        if cap < 1:
            raise ValueError("cap is at least 1")
        self.client = client
        self.cap = cap

    # --- reading -----------------------------------------------------------------------------

    def _list(self, path: str, key_: str, params: dict[str, str]) -> tuple[list[dict[str, Any]], bool]:
        """Up to ``cap`` items of a paged list, and whether there were more."""
        size = {"max_results": str(min(self.cap, PAGE_MAX[path]))}
        items: list[Any] = []
        token = ""
        pages = Pages(f"{self.client.host}{path}")
        while True:
            page = _object(self.client.get(path, params | size | ({"page_token": token} if token else {})),
                           "a page of the list")
            found = page.get(key_) or []
            if not isinstance(found, list):
                raise OddReply(f"the {key_} in a page aren't a list")
            items += found
            token = str(page.get("next_page_token") or "")
            if len(items) >= self.cap or not token:
                return [_object(x, f"one of the {key_}") for x in items[:self.cap]], len(items) > self.cap or bool(token)
            try:
                pages.follow(token)
            except PagingError as exc:
                raise DatabricksError(str(exc)) from None

    def _read(self, what: str, read: Callable[[], tuple[Any, bool]]) -> dict[str, Any]:
        """One read as a part: its value, or why it couldn't be read, with a next step."""
        base = {"schema": SCHEMA, "where": WORKSPACE, "host": self.client.host, "started": False}
        try:
            value, cut = read()
        except BadName as exc:
            return base | {"ok": False, "signed_in": True, "status": None, "error": f"Nothing was sent. {exc}"}
        except DatabricksAuthError as exc:
            return base | {"ok": False, "signed_in": False, "status": None, "error": str(exc)}
        except DatabricksError as exc:
            return base | {"ok": False, "signed_in": exc.status != 401, "status": exc.status,
                           "error": f"Couldn't read {what}. {exc}"}
        except (OddReply, TypeError, AttributeError) as exc:   # a list where an object belongs, say
            why = str(exc) if isinstance(exc, OddReply) else "a value isn't the type the API documents"
            return base | {"ok": False, "signed_in": True, "status": None,
                           "error": f"Databricks answered in a shape KratosForge doesn't know ({why}). "
                                    "Try again, or check it in Catalog Explorer in Databricks."}
        note = (f"Only the first {self.cap:,} are shown. Open the list in Catalog Explorer in Databricks to see "
                "the rest.") if cut else ""
        return base | {"ok": True, "signed_in": True, "value": value, "truncated": cut, "note": note}

    def _row(self, full_name: str, **fields: Any) -> dict[str, Any]:
        return fields | {"full_name": full_name, "where": WORKSPACE,
                         "key": key(WORKSPACE, full_name, self.client.host)}

    # --- the lists ---------------------------------------------------------------------------

    def catalogs(self) -> dict[str, Any]:
        def read() -> tuple[list[dict[str, Any]], bool]:
            found, cut = self._list(CATALOGS, "catalogs", {})
            rows = [self._row(_text(c.get("name"), NAME_MAX), name=_text(c.get("name"), NAME_MAX), kind="catalog",
                              sql=quote_part(_text(c.get("name"), NAME_MAX)), type=_text(c.get("catalog_type")),
                              comment=_text(c.get("comment")))
                    for c in found]
            return sorted(rows, key=lambda r: r["name"]), cut
        return self._read("the catalogs", read)

    def schemas(self, catalog: str) -> dict[str, Any]:
        def read() -> tuple[list[dict[str, Any]], bool]:
            cat = check_part(catalog, "catalog")
            found, cut = self._list(SCHEMAS, "schemas", {"catalog_name": cat})
            rows = []
            for s in found:
                name = _text(s.get("name"), NAME_MAX)
                rows.append(self._row(f"{cat}.{name}", name=name, catalog=cat, kind="schema",
                                      sql=f"{quote_part(cat)}.{quote_part(name)}", comment=_text(s.get("comment"))))
            return sorted(rows, key=lambda r: r["name"]), cut
        return self._read(f"the schemas in {_text(catalog)}", read)

    def _in_schema(self, path: str, key_: str, catalog: str, schema: str,
                   extra: dict[str, str], row: Callable[[dict[str, Any], str, str], dict[str, Any]]) -> dict[str, Any]:
        def read() -> tuple[list[dict[str, Any]], bool]:
            cat, sch = check_part(catalog, "catalog"), check_part(schema, "schema")
            found, cut = self._list(path, key_, {"catalog_name": cat, "schema_name": sch} | extra)
            return sorted((row(x, cat, sch) for x in found), key=lambda r: r["name"]), cut
        return self._read(f"the {key_} in {_text(catalog)}.{_text(schema)}", read)

    def _named(self, item: dict[str, Any], cat: str, sch: str, kind: str, **fields: Any) -> dict[str, Any]:
        name = _text(item.get("name"), NAME_MAX)
        return self._row(f"{cat}.{sch}.{name}", name=name, catalog=cat, schema=sch, kind=kind,
                         sql=".".join(quote_part(p) for p in (cat, sch, name)), comment=_text(item.get("comment")),
                         **fields)

    def tables(self, catalog: str, schema: str) -> dict[str, Any]:
        """Tables and views; ``kind`` tells them apart from table_type. Columns come from ``columns``."""
        def row(t: dict[str, Any], cat: str, sch: str) -> dict[str, Any]:
            table_type = _text(t.get("table_type"))
            return self._named(t, cat, sch, table_kind(table_type), table_type=table_type,
                               format=_text(t.get("data_source_format")))
        return self._in_schema(TABLES, "tables", catalog, schema, {"omit_columns": "true", "omit_properties": "true"},
                               row)

    def volumes(self, catalog: str, schema: str) -> dict[str, Any]:
        def row(v: dict[str, Any], cat: str, sch: str) -> dict[str, Any]:
            return self._named(v, cat, sch, "volume", volume_type=_text(v.get("volume_type")))
        return self._in_schema(VOLUMES, "volumes", catalog, schema, {}, row)

    def columns(self, name: str, catalog: str = SESSION_CATALOG, schema: str = SESSION_SCHEMA) -> dict[str, Any]:
        """One table's or view's columns, in their order, from the Tables API's GET of its full name.
        ``name`` is completed with the session's ``catalog`` and ``schema``, as in a Databricks session."""
        def read() -> tuple[dict[str, Any], bool]:
            full = parse(name, catalog, schema)
            t = _object(self.client.get(f"{TABLES}/{full.path}"), "the table")
            cols = t.get("columns") or []
            if not isinstance(cols, list):
                raise OddReply("the columns aren't a list")
            rows = []
            for i, c in enumerate(_object(c, "a column") for c in cols):
                position = c.get("position")
                rows.append({"name": _text(c.get("name"), NAME_MAX), "type": _text(c.get("type_text") or c.get("type_name")),
                             "nullable": c.get("nullable") is not False, "comment": _text(c.get("comment")),
                             "position": position if isinstance(position, int) else i})
            table_type = _text(t.get("table_type"))
            value = self._row(full.dotted, name=full.name, catalog=full.catalog, schema=full.schema,
                              kind=table_kind(table_type), table_type=table_type, sql=full.sql,
                              format=_text(t.get("data_source_format")), owner=_text(t.get("owner")),
                              location=_text(t.get("storage_location"), 2000), updated_at=_when(t.get("updated_at")),
                              comment=_text(t.get("comment")), columns=sorted(rows, key=lambda r: r["position"]))
            return value, False
        return self._read(f"the columns of {_text(name)}", read)

    def volume(self, catalog: str, schema: str, name: str) -> dict[str, Any]:
        """One volume's type, owner and path, and the files and folders at its top (up to FILES_CAP),
        from the Volumes API and the Files API's directory listing. Both are GETs: nothing is copied."""
        def read() -> tuple[dict[str, Any], bool]:
            cat, sch, vol = (check_part(p, w) for p, w in ((catalog, "catalog"), (schema, "schema"), (name, "volume")))
            parts = [quote(p, safe="") for p in (cat, sch, vol)]
            v = _object(self.client.get(f"{VOLUMES}/{'.'.join(parts)}"), "the volume")
            listing = _object(self.client.get(f"{DIRECTORIES}/Volumes/{'/'.join(parts)}",
                                              {"page_size": str(FILES_CAP)}), "the volume's files")
            found = listing.get("contents") or []
            if not isinstance(found, list):
                raise OddReply("the volume's files aren't a list")
            files = []
            for f in (_object(x, "a file") for x in found[:FILES_CAP]):
                size = f.get("file_size")
                files.append({"name": _text(f.get("name") or str(f.get("path") or "").rsplit("/", 1)[-1], NAME_MAX),
                              "folder": f.get("is_directory") is True,
                              "size": size if isinstance(size, int) and not isinstance(size, bool) and size >= 0 else None,
                              "modified": _when(f.get("last_modified"))})
            files.sort(key=lambda f: (not f["folder"], f["name"]))
            cut = len(found) > FILES_CAP or bool(listing.get("next_page_token"))
            value = self._named(v | {"name": v.get("name") or vol}, cat, sch, "volume", volume_type=_text(v.get("volume_type")),
                                owner=_text(v.get("owner")), location=_text(v.get("storage_location"), 2000),
                                path=f"/Volumes/{cat}/{sch}/{vol}", files=files)
            return value, cut
        return self._read(f"the volume {_text(catalog)}.{_text(schema)}.{_text(name)}", read)


def _when(value: Any) -> str:
    """Epoch milliseconds (as the Unity Catalog and Files APIs give a time) as an ISO time in UTC, or ""."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return ""
    try:
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, OSError, ValueError):
        return ""
