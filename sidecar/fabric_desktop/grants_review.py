"""Who can do what to a project's objects on Databricks and Snowflake: a read-only grants review (PB-146).

The access review (access.py) shows Fabric workspace roles and OneLake data access roles. A team that also
keeps its data in Unity Catalog or Snowflake reviews those grants here, beside them: one person, group or role
per row, the objects they hold privileges on, and the grants worth a second look.

Read only. Nothing here grants, revokes or changes anything, starts a warehouse or a cluster, or bills:

    Databricks   GET /api/2.1/unity-catalog/permissions/{securable_type}/{full_name}   (direct grants)
    Snowflake    SHOW GRANTS ON {DATABASE | SCHEMA | TABLE | VIEW} "db"."schema"."name"  (no warehouse)

Each platform's part says which connection read it and as whom (the signed-in Databricks account on its
host; the Snowflake connection's role, or its default role), because a grant the reader can't see isn't
listed: what is shown is what that connection may see, never more. An object that can't be read keeps its
reason and doesn't stop the others.

Names. A Unity Catalog name is checked part by part (databricks_catalog.check_part) before anything is sent,
and each part is percent-encoded on its own in the URL path. A Snowflake database and schema are matched as
SHOW lists them (snowflake_objects.Browser), then every name is quoted exactly as Snowflake lists it.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from .engines import databricks_catalog as uc
from .engines.databricks_auth import DatabricksAuthError
from .engines.databricks_discovery import OddReply, _object
from .engines.databricks_sql import DatabricksError
from .engines.snowflake_remote import SnowflakeError, _find, _ident, _literal
from .paging import Pages, PagingError

SCHEMA = "kratosforge.grants-review/1"
PERMISSIONS = "/api/2.1/unity-catalog/permissions"
MAX_OBJECTS = 200        # objects read in one review; more is refused, never cut silently
SHOW_CAP = 10_000        # grants kept for one Snowflake object; more is reported, never cut silently
UC_PAGES = 50            # pages of one Unity Catalog permissions answer followed; more is reported
_TEXT_MAX = 300
_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

# Unity Catalog securable types this review reads, and how many name parts each has.
UC_PARTS = {"catalog": 1, "schema": 2, "table": 3, "volume": 3}
# Snowflake objects this review reads.
SF_KINDS = ("database", "schema", "table", "view")

# Privileges that let the holder change data or who else may use it.
UC_CHANGE = {"MODIFY", "WRITE_VOLUME", "ALL_PRIVILEGES", "MANAGE", "CREATE_TABLE", "CREATE_SCHEMA"}
UC_MANAGE = {"ALL_PRIVILEGES", "MANAGE"}
UC_EVERYONE = {"account users", "users"}
SF_CHANGE = {"INSERT", "UPDATE", "DELETE", "TRUNCATE", "OWNERSHIP", "ALL", "MODIFY"}


def _text(value: Any, limit: int = _TEXT_MAX) -> str:
    """One line of plain text: control characters folded to spaces, cut to ``limit``."""
    line = " ".join("".join(c if c.isprintable() else " " for c in str(value if value is not None else "")).split())
    return line if len(line) <= limit else line[:limit - 1].rstrip() + "…"


def _objects(objects: Any, kinds: Any) -> list[tuple[str, str]]:
    """``objects`` as [(kind, name)], or ValueError naming what to change. Nothing has been sent yet."""
    if not isinstance(objects, list) or not objects:
        raise ValueError("Name at least one object to review, like {\"kind\": \"table\", \"name\": \"main.sales.orders\"}.")
    if len(objects) > MAX_OBJECTS:
        raise ValueError(f"A review reads at most {MAX_OBJECTS} objects, and {len(objects)} were named. "
                         "Review a schema or a smaller set of tables.")
    out = []
    for o in objects:
        kind = str(o.get("kind") or "").lower() if isinstance(o, dict) else ""
        name = o.get("name") if isinstance(o, dict) else None
        if kind not in kinds:
            raise ValueError(f"An object's kind is one of {', '.join(kinds)}. Check the kind {_text(kind)!r}.")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("An object's name is empty. Give its full name.")
        out.append((kind, name))
    return out


def _part(platform: str, connection: str, read_as: str) -> dict[str, Any]:
    return {"platform": platform, "connection": _text(connection), "read_as": read_as, "objects": []}


# ---- Databricks Unity Catalog


def _uc_name(kind: str, name: str) -> list[str]:
    parts = uc.split_name(name)
    if len(parts) != UC_PARTS[kind]:
        want = {1: "catalog", 2: "catalog.schema", 3: "catalog.schema.name"}[UC_PARTS[kind]]
        raise uc.BadName(f"A {kind} is named as {want}, and {_text(name)!r} has {len(parts)} part{'' if len(parts) == 1 else 's'}. Check the name.")
    what = ("catalog", "schema", kind)[:len(parts)] if kind != "catalog" else ("catalog",)
    return [uc.check_part(p, w) for p, w in zip(parts, what, strict=True)]


def _uc_assignments(client: Any, path: str) -> tuple[list[Any], bool]:
    """Every privilege assignment on one securable, following ``next_page_token`` up to UC_PAGES pages, and
    whether there were more (never cut silently)."""
    found: list[Any] = []
    token = ""
    pages = Pages(f"{client.host}{path}")
    for _ in range(UC_PAGES):
        answer = _object(client.get(path, {"page_token": token} if token else {}), "the grants")
        page = answer.get("privilege_assignments") or []
        if not isinstance(page, list):
            raise OddReply("the privilege assignments aren't a list")
        found += page
        token = str(answer.get("next_page_token") or "")
        if not token:
            return found, False
        try:
            pages.follow(token)
        except PagingError as exc:
            raise DatabricksError(str(exc)) from None
    return found, True


def principal_kind(name: str) -> str:
    """What a Unity Catalog principal most likely is: Unity Catalog names users by email, apps by application
    id, and groups by name. ``everyone`` is the account-wide group."""
    if name.lower() in UC_EVERYONE:
        return "everyone"
    if _GUID.fullmatch(name):
        return "app"
    return "user" if "@" in name else "group"


def databricks(client: Any, objects: Any, connection: str = "") -> dict[str, Any]:
    """The direct grants on ``objects`` ([{kind, name}], kind in UC_PARTS) in the workspace ``client`` signs in
    to (databricks_sql.Client). Only GETs."""
    items = _objects(objects, tuple(UC_PARTS))
    part = _part("databricks", connection or client.host, f"the account signed in to {client.host}")
    for kind, name in items:
        row: dict[str, Any] = {"kind": kind, "name": _text(name), "grants": []}
        try:
            parts = _uc_name(kind, name)
            full = ".".join(parts)
            row["name"] = full
            found, more = _uc_assignments(client, f"{PERMISSIONS}/{kind}/{'.'.join(quote(p, safe='') for p in parts)}")
            if more:
                row["error"] = (f"Only the first {UC_PAGES} pages of grants on {full} were read, so some may be "
                                "missing. Review the rest in Catalog Explorer.")
            for a in found:
                a = _object(a, "one privilege assignment")
                who = _text(a.get("principal"))
                privs = sorted({_text(p).upper() for p in a.get("privileges") or [] if isinstance(p, str)})
                if who and privs:
                    row["grants"].append({"principal": who, "kind": principal_kind(who), "privileges": privs})
        except uc.BadName as exc:
            row["error"] = f"Nothing was sent. {exc}"
        except DatabricksAuthError as exc:
            row["error"] = str(exc)
        except DatabricksError as exc:
            row["error"] = (f"Couldn't read the grants on {row['name']}. {exc}" if exc.status != 403 else
                            f"The account signed in to {client.host} can't read the grants on {row['name']}. "
                            "Ask its owner or a metastore admin for MANAGE or ownership, or review it in Catalog "
                            "Explorer.")
        except (OddReply, TypeError, AttributeError) as exc:
            why = str(exc) if isinstance(exc, OddReply) else "a value isn't the type the API documents"
            row["error"] = (f"Databricks answered in a shape KratosForge doesn't know ({why}). Try again, or check "
                            "the grants in Catalog Explorer.")
        part["objects"].append(row)
    return part


# ---- Snowflake


def _sf_target(browser: Any, kind: str, name: str) -> tuple[str, str]:
    """(the SHOW GRANTS ON clause, the name as shown) with every part matched as Snowflake lists it."""
    parts = name.split(".")
    want = {"database": 1, "schema": 2, "table": 3, "view": 3}[kind]
    if len(parts) != want or not all(parts):
        shape = {1: "database", 2: "database.schema", 3: "database.schema.name"}[want]
        raise ValueError(f"A {kind} is named as {shape}, and {_text(name)!r} isn't. Check the name.")
    if kind == "database":
        db = browser.database(parts[0])
        return f"DATABASE {_ident(db)}", db
    db, sch = browser.schema(parts[0], parts[1])
    if kind == "schema":
        return f"SCHEMA {_ident(db)}.{_ident(sch)}", f"{db}.{sch}"
    show = "TABLES" if kind == "table" else "VIEWS"
    found = _find(browser._show(f"SHOW {show} LIKE {_literal(parts[2])} IN SCHEMA {_ident(db)}.{_ident(sch)} "
                                f"LIMIT {SHOW_CAP}", SHOW_CAP), parts[2])
    if not found:
        raise SnowflakeError(f"{kind.capitalize()} {_text(parts[2])} doesn't exist in {_text(db)}.{_text(sch)}, or "
                             f"{browser._as_role()} can't see it. Check the name.")
    obj = str(found["name"])
    return f"{kind.upper()} {_ident(db)}.{_ident(sch)}.{_ident(obj)}", f"{db}.{sch}.{obj}"


def snowflake(browser: Any, objects: Any, connection: str = "") -> dict[str, Any]:
    """The grants on ``objects`` ([{kind, name}], kind in SF_KINDS) as ``browser``'s role sees them
    (snowflake_objects.Browser). Only SHOW commands, with no warehouse."""
    items = _objects(objects, SF_KINDS)
    part = _part("snowflake", connection, browser._as_role())
    for kind, name in items:
        row: dict[str, Any] = {"kind": kind, "name": _text(name), "grants": []}
        try:
            on, shown = _sf_target(browser, kind, name)
            row["name"] = _text(shown)
            by: dict[tuple[str, str], dict[str, Any]] = {}
            listed = browser._show(f"SHOW GRANTS ON {on}", SHOW_CAP + 1)
            if len(listed) > SHOW_CAP:
                listed = listed[:SHOW_CAP]
                row["error"] = (f"{shown} has more than {SHOW_CAP:,} grants, so only the first {SHOW_CAP:,} are listed. "
                                "Review the rest in Snowflake.")
            for g in listed:
                to = _text(g.get("granted_to")).upper()
                who = _text(g.get("grantee_name"))
                priv = _text(g.get("privilege")).upper()
                if not who or not priv:
                    continue
                kind_ = {"ROLE": "role", "DATABASE_ROLE": "role", "USER": "user", "SHARE": "share",
                         "APPLICATION": "app", "APPLICATION_ROLE": "app"}.get(to.replace(" ", "_"), "role")
                if kind_ == "role" and who.upper() == "PUBLIC":
                    kind_ = "everyone"
                entry = by.setdefault((kind_, who), {"principal": who, "kind": kind_, "privileges": [],
                                                     "grant_option": []})
                entry["privileges"].append(priv)
                if str(g.get("grant_option") or "").lower() == "true":
                    entry["grant_option"].append(priv)
            row["grants"] = [e | {"privileges": sorted(set(e["privileges"])),
                                  "grant_option": sorted(set(e["grant_option"]))} for e in by.values()]
        except ValueError as exc:
            row["error"] = f"Nothing was sent. {exc}"
        except SnowflakeError as exc:
            row["error"] = f"Couldn't read the grants on {row['name']}. {exc}"
        except (TypeError, AttributeError):   # a row that isn't one Snowflake sends: this object only
            row["error"] = (f"Snowflake answered in a shape KratosForge doesn't know for {row['name']}. Try again, or "
                            "check the grants in Snowflake.")
        part["objects"].append(row)
    return part


# ---- the review


def _flags(platform: str, kind: str, grants: list[dict[str, Any]]) -> list[str]:
    out: list[str] = []
    for g in grants:
        privs = set(g["privileges"])
        on = g["object"]
        if kind == "everyone":
            who = "Everyone in the account" if platform == "databricks" else "Every role in the account (PUBLIC)"
            out.append(f"{who} can use {on} ({', '.join(sorted(privs))})")
        if kind == "share":
            out.append(f"{on} is shared outside the account through this share")
        if platform == "databricks" and kind == "user" and privs & UC_MANAGE:
            out.append(f"Can grant others access to {on} ({', '.join(sorted(privs & UC_MANAGE))}). Granting it "
                       "to a group is easier to review.")
        elif platform == "databricks" and kind == "user" and privs & UC_CHANGE:
            out.append(f"Can change {on} directly ({', '.join(sorted(privs & UC_CHANGE))}). Granting it to a "
                       "group is easier to review.")
        if platform == "snowflake" and g.get("grant_option"):
            out.append(f"Can pass on {', '.join(g['grant_option'])} on {on} to other roles (WITH GRANT OPTION)")
        if platform == "snowflake" and kind == "user" and privs & SF_CHANGE:
            out.append(f"A user, not a role, can change {on} ({', '.join(sorted(privs & SF_CHANGE))})")
    return out


def review(parts: list[dict[str, Any]]) -> dict[str, Any]:
    """``parts`` from databricks() and snowflake(): one row per person, group or role on each connection,
    with every object they hold privileges on and the grants worth a second look. Flagged rows first."""
    rows: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for p in parts:
        for o in p["objects"]:
            for g in o.get("grants") or []:
                # A Snowflake user and a role may share a name: they are different grantees.
                row = rows.setdefault((p["platform"], p["connection"], g["kind"], g["principal"]),
                                      {"platform": p["platform"], "connection": p["connection"],
                                       "read_as": p["read_as"], "principal": g["principal"], "kind": g["kind"],
                                       "grants": [], "flags": []})
                row["grants"].append({"object": o["name"], "object_kind": o["kind"], "privileges": g["privileges"],
                                      **({"grant_option": g["grant_option"]} if g.get("grant_option") else {})})
    for row in rows.values():
        row["flags"] = _flags(row["platform"], row["kind"], row["grants"])
    people = sorted(rows.values(), key=lambda r: (not r["flags"], r["platform"], r["kind"] != "user",
                                                  r["principal"].lower()))
    unread = [{"platform": p["platform"], "connection": p["connection"], "kind": o["kind"], "name": o["name"],
               "error": o["error"]} for p in parts for o in p["objects"] if o.get("error")]
    return {"schema": SCHEMA, "read_only": True,
            "platforms": [{k: p[k] for k in ("platform", "connection", "read_as")} |
                          {"objects": len(p["objects"]), "unread": sum(bool(o.get("error")) for o in p["objects"])}
                          for p in parts],
            "people": people, "flagged": sum(bool(r["flags"]) for r in people), "unread": unread}
