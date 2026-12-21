"""Snowflake object changes from a project: plan, then deploy after a confirm (PB-143, Preview; tested against
fakes, not a live account).

A project's Snowflake objects are CREATE statements in ``.sql`` files under one folder. ``plan`` reads them on
this PC, asks Snowflake what is in the chosen database and schema now, and lists what deploying would do. It
changes nothing in Snowflake. ``deploy`` plans again, stops if the plan differs from the one the person saw,
and only then sends the statements, one at a time. This is the same pattern as Databricks bundle deploys
(engines/databricks_bundles.py).

Calls go through Snowflake's SQL API with engines/snowflake_remote.py's client, as the connection's role and
with no warehouse, so nothing here resumes one:

    SHOW <objects> LIKE '<name>' IN SCHEMA "db"."schema"    does it exist (cloud services, no warehouse)
    SELECT GET_DDL('<type>', '"db"."schema"."name"')       its definition now, to compare
    CREATE [OR REPLACE] <object> ...                        deploy only, after the confirm
    DROP <object> "db"."schema"."name"                      deploy only, and only when asked for

UNVERIFIED against a live account: that GET_DDL answers without a warehouse, the text GET_DDL gives for each
kind, and GET_DDL's type name for a dynamic table. A definition is compared with GET_DDL's text token by token
(Snowflake's tokenizer: case of unquoted words, spaces and comments don't count), so a difference only in how
Snowflake rewrites the text can show as a change. The plan says when a row comes from that comparison.

What each kind's change does (Snowflake's documented CREATE OR REPLACE behaviour):

- view, secure view, file format, task: replaced. A task comes back suspended, as a new task does.
- dynamic table, stream: rebuilt. A dynamic table refreshes all its rows again, and a stream loses its
  offset. These count as destructive.
- table, sequence: created only. A table that differs isn't replaced (that would drop its rows), and a
  sequence that differs would start counting again. The plan marks them "Change it yourself" and deploy refuses
  until they're fixed or removed.

A drop is planned only with ``drop_missing``: objects of these kinds in the schema that no definition names.
A plan with a drop or a rebuild, or any plan for the profile's prod environment, needs the target
(``DATABASE.SCHEMA`` as shown) typed back. A deploy to prod is recorded first through ``record``, and refused if
it can't be recorded. Statements run in file order, drops last. DDL in Snowflake commits as it runs, so a failure
partway leaves the statements before it done: the answer lists what ran, what failed and what didn't run.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from sqlglot.dialects.snowflake import Snowflake
from sqlglot.errors import TokenError
from sqlglot.tokens import Token, TokenType

from .. import redact
from ..snowflake_objects_validate import _split
from .snowflake_auth import provider_for
from .snowflake_objects import SHOW_LIMIT, Browser, read_rows
from .snowflake_remote import Client, SnowflakeError, _find, _ident, _literal, rows

SCHEMA = "kratosforge.snowflake-deploy/1"
LABEL = "Preview: tested against a fake Snowflake, not a live account."
MAX_FILES = 200
MAX_FILE_BYTES = 1_000_000
MAX_STATEMENTS = 500
_STRINGS = (TokenType.STRING, TokenType.RAW_STRING, TokenType.NATIONAL_STRING)


@dataclass(frozen=True)
class Kind:
    key: str          # the kind's id in a plan
    label: str        # how a person reads it
    show: str         # SHOW <show> ... IN SCHEMA
    ddl: str          # GET_DDL's object type
    change: str       # "replace", "rebuild" (replace, losing state) or "create" (created only)
    words: tuple[str, ...]   # the keywords after CREATE [OR REPLACE] that name it, in order


# Longest keyword runs first, so DYNAMIC TABLE is never read as TABLE.
KINDS = (
    Kind("dynamic_table", "dynamic table", "DYNAMIC TABLES", "TABLE", "rebuild", ("DYNAMIC", "TABLE")),
    Kind("file_format", "file format", "FILE FORMATS", "FILE_FORMAT", "replace", ("FILE", "FORMAT")),
    Kind("view", "view", "VIEWS", "VIEW", "replace", ("VIEW",)),
    Kind("task", "task", "TASKS", "TASK", "replace", ("TASK",)),
    Kind("stream", "stream", "STREAMS", "STREAM", "rebuild", ("STREAM",)),
    Kind("table", "table", "TABLES", "TABLE", "create", ("TABLE",)),
    Kind("sequence", "sequence", "SEQUENCES", "SEQUENCE", "create", ("SEQUENCE",)),
)
_NOT_NAMES = {"AS", "SELECT", "WITH", "CLONE", "LIKE", "COPY"}   # words after the kind that start the body, not a name
_MODIFIERS = {"SECURE", "TRANSIENT", "TEMPORARY", "TEMP", "RECURSIVE"}
ACTIONS = {"create": "Create", "replace": "Replace", "rebuild": "Rebuild", "unchanged": "No change",
           "blocked": "Change it yourself", "drop": "Drop"}
DESTRUCTIVE = {"rebuild", "drop"}


class DeployError(ValueError):
    """The definitions can't be planned or deployed as asked; nothing was sent to Snowflake."""


@dataclass
class Definition:
    """One CREATE statement from the project."""
    kind: Kind
    name: str            # as Snowflake resolves it: unquoted in upper case, quoted as written
    where: str           # file and statement number, for messages
    text: str
    body: tuple[tuple[str, str], ...]    # the tokens after the name, normalized
    kind_start: int = 0  # where the kind's first keyword (or a modifier before it) starts in ``text``
    name_end: int = 0    # where the name ends in ``text``
    if_not_exists: tuple[int, int] | None = None   # where IF NOT EXISTS is in ``text``, to take it out
    modifiers: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- reading the definitions on this PC


def _word(tok: Token) -> str:
    return "" if tok.token_type in _STRINGS or tok.token_type == TokenType.IDENTIFIER else tok.text.upper()


def _normalized(tokens: list[Token]) -> tuple[tuple[str, str], ...]:
    """Tokens as Snowflake reads them: unquoted words in upper case, quoted names and strings as written,
    without a final semicolon. Comments and spaces aren't tokens."""
    out = [(t.token_type.name, t.text if t.token_type in _STRINGS or t.token_type == TokenType.IDENTIFIER
            else t.text.upper()) for t in tokens]
    while out and out[-1][0] == TokenType.SEMICOLON.name:
        out.pop()
    return tuple(out)


def _part(tok: Token) -> str | None:
    if tok.token_type == TokenType.IDENTIFIER:
        return tok.text
    if tok.token_type in _STRINGS or tok.text.upper() in _NOT_NAMES or not tok.text[:1].isalpha() and tok.text[:1] != "_":
        return None
    return tok.text.upper()


def parse(text: str, where: str, database: str, schema: str) -> Definition:
    """One CREATE statement: its kind, its name in ``database``.``schema``, and its body. A name qualified with
    another database or schema, or a kind this doesn't deploy, is refused by name."""
    try:
        tokens = Snowflake().tokenize(text)
    except TokenError:
        raise DeployError(f"{where} can't be read, often because of an unclosed quote or comment. "
                          "Close it, then plan again.") from None
    i = 0

    def word(k: int) -> str:
        return _word(tokens[k]) if k < len(tokens) else ""
    if word(0) != "CREATE":
        raise DeployError(f"{where} isn't a CREATE statement. A project's Snowflake files hold object definitions "
                          "only: move other statements out of the folder.")
    i = 1
    if word(i) == "OR" and word(i + 1) in ("REPLACE", "ALTER"):
        i += 2
    kind_start = tokens[i].start if i < len(tokens) else len(text)
    modifiers = []
    while word(i) in _MODIFIERS:
        modifiers.append(word(i))
        i += 1
    if {"TEMPORARY", "TEMP"} & set(modifiers):
        raise DeployError(f"{where} creates a temporary object, which lasts only for one session. Remove TEMPORARY.")
    kind = next((k for k in KINDS if tuple(word(i + n) for n in range(len(k.words))) == k.words), None)
    if kind is None:
        found = " ".join(w for w in (word(i), word(i + 1)) if w) or "this object"
        raise DeployError(f"{where} creates {found.lower()}, which this deploy doesn't handle yet. It deploys "
                          "tables, views, dynamic tables, tasks, streams, sequences and file formats. Create the "
                          "others in a Snowflake worksheet, and move their files out of the folder.")
    i += len(kind.words)
    if_not_exists = None
    if word(i) == "IF" and word(i + 1) == "NOT" and word(i + 2) == "EXISTS":
        if_not_exists = (tokens[i].start, tokens[i + 2].end + 1)
        i += 3
    parts: list[str] = []
    while i < len(tokens):
        part = _part(tokens[i])
        if part is None:
            break
        parts.append(part)
        i += 1
        if i < len(tokens) and tokens[i].token_type == TokenType.DOT and len(parts) < 3:
            i += 1
            continue
        break
    if not parts:
        raise DeployError(f"{where} has no {kind.label} name after CREATE {' '.join(kind.words)}. Name it.")
    name_end = tokens[i - 1].end + 1
    qualifier = parts[:-1]
    wanted = [database, schema][-len(qualifier):] if qualifier else []
    if [q for q in qualifier] != wanted:
        raise DeployError(f"{where} names {'.'.join(parts)}, outside the target {database}.{schema}. Leave the "
                          "name unqualified, so the plan puts it in the target.")
    return Definition(kind, parts[-1], where, text, _normalized(tokens[i:]), kind_start, name_end, if_not_exists,
                      modifiers)


def definitions(folder: str, database: str, schema: str) -> list[Definition]:
    """Every CREATE statement in the ``.sql`` files under ``folder``, in path order. Two definitions of one
    object are refused, and so is a folder with none."""
    root = Path(folder or "")
    if not folder or not root.is_absolute() or not root.is_dir():
        raise DeployError("Pick the project folder that holds the Snowflake .sql files.")
    files = sorted(p for p in root.rglob("*.sql") if p.is_file() and not p.is_symlink())
    if len(files) > MAX_FILES:
        raise DeployError(f"That folder has more than {MAX_FILES} .sql files. Pick the folder for one schema.")
    found: list[Definition] = []
    seen: dict[tuple[str, str], str] = {}
    for path in files:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise DeployError(f"{path.name} is larger than 1 MB. Split it into one file per object.")
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            raise DeployError(f"{path.name} can't be read as UTF-8 text. Save it as UTF-8, then plan again.") from None
        try:
            statements = _split(text)
        except TokenError:
            raise DeployError(f"{path.name} can't be read, often because of an unclosed quote or comment. "
                              "Close it, then plan again.") from None
        for n, statement in enumerate(statements, 1):
            rel = path.relative_to(root).as_posix()
            where = rel if len(statements) == 1 else f"{rel} (statement {n})"
            item = parse(statement, where, database, schema)
            key = (item.kind.show, item.name)
            if key in seen:
                raise DeployError(f"{item.kind.label.capitalize()} {item.name} is defined twice, in {seen[key]} and "
                                  f"{where}. Keep one.")
            seen[key] = where
            found.append(item)
            if len(found) > MAX_STATEMENTS:
                raise DeployError(f"That folder defines more than {MAX_STATEMENTS} objects. Pick the folder for one "
                                  "schema.")
    if not found:
        raise DeployError("That folder has no CREATE statements in .sql files.")
    return found


def _statement(item: Definition, replace: bool) -> str:
    """The definition as sent: CREATE, or CREATE OR REPLACE for a change, with any OR REPLACE, OR ALTER or IF NOT
    EXISTS the file had taken out, so a create never replaces an object made since the plan and never passes
    over one silently. The rest is the file's own text."""
    text = item.text
    if item.if_not_exists is not None:
        start, end = item.if_not_exists
        text = text[:start] + text[end:].lstrip()
    rest = text[item.kind_start:].rstrip()
    while rest.endswith(";"):
        rest = rest[:-1].rstrip()
    return ("CREATE OR REPLACE " if replace else "CREATE ") + rest


# ---------------------------------------------------------------- what Snowflake has now


class _Target:
    def __init__(self, connection: dict[str, Any], database: str, schema: str, client: Client | None,
                 http: Any, sleep: Callable[[float], None]):
        self.browser = Browser(connection, client, http=http, sleep=sleep)
        self.client = self.browser.client
        self.role = self.browser.role
        self.database, self.schema = self.browser.schema(database, schema)
        self.scope = f"{_ident(self.database)}.{_ident(self.schema)}"

    def run(self, sql: str) -> dict[str, Any]:
        return self.client.statement(sql, role=self.role, database=self.database, schema=self.schema)

    def listed(self, kind: Kind, name: str = "") -> list[dict[str, Any]]:
        like = f" LIKE {_literal(name)}" if name else ""
        return read_rows(self.client, self.run(f"SHOW {kind.show}{like} IN SCHEMA {self.scope} LIMIT {SHOW_LIMIT}"),
                         SHOW_LIMIT)

    def ddl(self, kind: Kind, name: str) -> str:
        found = rows(self.run(f"SELECT GET_DDL({_literal(kind.ddl)}, {_literal(self.scope + '.' + _ident(name))})"))
        if len(found) != 1 or len(found[0]) != 1:
            raise SnowflakeError(f"Snowflake gave no definition for {kind.label} {name}.")
        return str(next(iter(found[0].values())) or "")


def _body_of(ddl: str, kind: Kind, target: _Target) -> tuple[tuple[str, str], ...] | None:
    """GET_DDL's text, normalized as a definition's body is; None when it can't be read."""
    try:
        return parse(_split(ddl)[0], "Snowflake's definition", target.database, target.schema).body
    except (DeployError, TokenError, IndexError):
        return None


# ---------------------------------------------------------------- plan and deploy


def _row(item: Definition | None, kind: Kind, name: str, action: str, statement: str, note: str = "") -> dict[str, Any]:
    return {"kind": kind.key, "kind_label": kind.label, "name": name, "action": action,
            "action_label": ACTIONS[action], "destructive": action in DESTRUCTIVE, "statement": statement,
            "source": item.where if item else "", "note": note}


def digest(found: list[dict[str, Any]], target: str) -> str:
    """What the person saw: every row's kind, name, action and statement, and the target."""
    shown = [[r["kind"], r["name"], r["action"], r["statement"]] for r in found]
    return hashlib.sha256(json.dumps([target, shown], ensure_ascii=False).encode()).hexdigest()


def _plan(target: _Target, items: list[Definition], drop_missing: bool) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items:
        kind = item.kind
        exists = _find(target.listed(kind, item.name), item.name)
        if exists is None:
            out.append(_row(item, kind, item.name, "create", _statement(item, replace=False)))
            continue
        name = str(exists.get("name") or item.name)
        now = _body_of(target.ddl(kind, name), kind, target)
        if now == item.body:
            out.append(_row(item, kind, name, "unchanged", "", "Snowflake's definition matches the file."))
            continue
        note = ("Snowflake's definition couldn't be read to compare, so it is treated as changed."
                if now is None else "Snowflake's definition differs from the file.")
        if kind.change == "create":
            why = ("Replacing a table drops its rows" if kind.key == "table"
                   else "Replacing a sequence starts its count again")
            out.append(_row(item, kind, name, "blocked", "", f"{note} {why}, so this deploy won't. Change it with "
                            "ALTER in a Snowflake worksheet, or make the file match, then plan again."))
            continue
        action = kind.change
        if action == "rebuild":
            note += (" Replacing it refreshes all its rows again." if kind.key == "dynamic_table"
                     else " Replacing it loses its offset, so changes before now aren't read again.")
        elif kind.key == "task":
            note += " The replaced task is suspended until it's resumed."
        out.append(_row(item, kind, name, action, _statement(item, replace=True), note))
    if drop_missing:
        defined = {(i.kind.show, i.name) for i in items}
        dynamic = {i.name for i in items if i.kind.key == "dynamic_table"}
        for kind in KINDS:
            for r in target.listed(kind):
                name = str(r.get("name") or "")
                if kind.key == "table" and (name in dynamic or str(r.get("is_dynamic") or "N").upper() == "Y"):
                    continue  # SHOW TABLES may list dynamic tables too (UNVERIFIED): those are dynamic tables'
                if name and (kind.show, name) not in defined:
                    out.append(_row(None, kind, name, "drop",
                                    f"DROP {' '.join(kind.words)} {target.scope}.{_ident(name)}",
                                    "No file in the project defines it."))
    return out


def plan(folder: str, connection: dict[str, Any], database: str, schema: str, environment: str = "", *,
         drop_missing: bool = False, client: Client | None = None, http: Any = None,
         sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """What deploying the project's Snowflake definitions to ``database``.``schema`` would do. Changes nothing
    in Snowflake. ``environment`` is the profile environment the connection belongs to: prod needs a typed
    confirm."""
    target = _Target(connection, database, schema, client, http, sleep)
    items = definitions(folder, target.database, target.schema)
    found = _plan(target, items, drop_missing)
    shown = f"{target.database}.{target.schema}"
    production = (environment or "").lower() == "prod"
    destructive = any(r["destructive"] for r in found)
    return {"schema": SCHEMA, "label": LABEL, "target": shown, "environment": environment or "",
            "production": production, "rows": found, "digest": digest(found, shown),
            "blocked": [r for r in found if r["action"] == "blocked"],
            "changes": sum(r["action"] not in ("unchanged", "blocked") for r in found),
            "needs_typed_confirm": production or destructive, "drop_missing": bool(drop_missing)}


def deploy(folder: str, connection: dict[str, Any], database: str, schema: str, environment: str, seen_digest: str,
           typed: str = "", *, drop_missing: bool = False, record: Callable[[dict[str, Any]], None] | None = None,
           client: Client | None = None, http: Any = None,
           sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """Deploy, if a fresh plan is still the one with ``seen_digest``. A plan that drops or rebuilds, or any
    deploy to prod, needs ``typed`` == the target as shown. A deploy to prod is recorded through ``record``
    before anything is sent, and refused if it can't be."""
    now = plan(folder, connection, database, schema, environment, drop_missing=drop_missing, client=client,
               http=http, sleep=sleep)
    if now["digest"] != (seen_digest or ""):
        return {"ok": False, "changed": True, "plan": now,
                "message": "The plan changed since you looked: Snowflake or the files changed. Check the new plan."}
    if now["blocked"]:
        names = ", ".join(r["name"] for r in now["blocked"][:5])
        return {"ok": False, "plan": now, "message": f"Some objects can't be changed by this deploy ({names}). "
                "Change them in a Snowflake worksheet or make the files match, then plan again."}
    if now["needs_typed_confirm"] and typed != now["target"]:
        return {"ok": False, "needs_typed_confirm": True, "plan": now,
                "message": f"Type {now['target']} to confirm this deploy."}
    todo = [r for r in now["rows"] if r["action"] in ("create", "replace", "rebuild")] + \
        [r for r in now["rows"] if r["action"] == "drop"]
    if not todo:
        return {"ok": True, "ran": [], "failed": None, "not_run": [], "plan": now, "message": "Nothing to change."}
    if now["production"]:
        if record is None:
            return {"ok": False, "plan": now, "message": "A deploy to prod is recorded first, and this one can't be "
                    "recorded here, so nothing was sent."}
        try:
            record({"action": "snowflake_deploy", "target": now["target"], "environment": now["environment"],
                    "digest": now["digest"], "changes": [[r["action"], r["kind"], r["name"]] for r in todo]})
        except Exception as exc:  # noqa: BLE001 - fail closed: an unrecorded prod deploy isn't sent
            return {"ok": False, "plan": now, "message": "The deploy couldn't be recorded "
                    f"({type(exc).__name__}), so nothing was sent to prod."}
    target = _Target(connection, database, schema, client, http, sleep)
    ran: list[dict[str, Any]] = []
    for k, r in enumerate(todo):
        try:
            target.run(r["statement"])
        except SnowflakeError as exc:
            failed = {k2: r[k2] for k2 in ("kind", "name", "action")} | {"message": redact.one_line(str(exc))[:400]}
            return {"ok": False, "ran": ran, "failed": failed, "not_run": [_short(x) for x in todo[k + 1:]],
                    "plan": now, "message": f"{ACTIONS[r['action']]} {r['kind_label']} {r['name']} failed, so the "
                    "rest wasn't sent. What ran before it stays done: Snowflake commits each change as it runs."}
        ran.append(_short(r))
    return {"ok": True, "ran": ran, "failed": None, "not_run": [], "plan": now,
            "message": f"Deployed {len(ran)} change{'s' if len(ran) != 1 else ''} to {now['target']}."}


def _short(r: dict[str, Any]) -> dict[str, Any]:
    return {k: r[k] for k in ("kind", "name", "action")}


def client_for(connection: dict[str, Any], http: Any = None, sleep: Callable[[float], None] = time.sleep) -> Client:
    return Client(provider_for(connection), http=http, sleep=sleep)
