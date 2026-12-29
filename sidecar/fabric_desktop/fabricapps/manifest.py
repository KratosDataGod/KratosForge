"""The app manifest: one Fabric App's choices, the source of truth App Studio works from (WR-771).

It is plain JSON, versioned by ``"manifest"``, with a fixed set of fields. It never holds a secret: a
token, password, key or connection string can't be written into it or loaded from it, so it can be
committed with the app and handed to an AI coding agent as it is. ``validate`` lists every problem,
``dumps`` and ``loads`` refuse a manifest with any.

Sources (``sources``) are Rayfin connectors: each names the Fabric item it reads by workspace and item
id, the identity it reads as (the app's, or each signed-in person's) and the operations it allows.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

from .. import redact

MANIFEST_VERSION = 1
FILE_NAME = "kratosforge-app.json"
MAX_BYTES = 256_000

AUDIENCES = ("internal", "external", "public", "customer", "partner")
WORKSPACE_KINDS = ("unknown", "capacity", "pro")
DATABASES = ("none", "app-database")
DIALECTS = ("mssql", "postgresql")
HOSTING_ACCESS = ("protected", "public")
IDENTITIES = ("application", "delegated")
# Rayfin connector type -> the kind of Fabric item it reads, and the operations it may allow
SOURCE_TYPES = {
    "fabric-sqlanalytics": ("lakehouse", {"read"}),
    "fabric-warehouse": ("warehouse", {"read"}),
    "fabric-sqldatabase": ("sql-database", {"read", "create", "update", "delete"}),
    "fabric-semanticmodel": ("semantic-model", {"executeQuery"}),
}
MAX_SOURCES = 50
MAX_REDIRECTS = 20
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,99}$")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_SOURCE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
_GUID = re.compile(r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$")
_VERSION = re.compile(r"^[0-9A-Za-z.+-]{1,40}$")
_REDIRECT = re.compile(r"^https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?$")
TEXT_LIMIT = 2000

_FIELDS: dict[str, set[str]] = {
    "": {"manifest", "identity", "audience", "workspace_kind", "auth", "database", "functions", "storage",
         "hosting", "sources", "template"},
    "identity": {"id", "name", "version", "description"},
    "auth": {"enabled", "fabric_sso", "external_entra_exchange", "email_sign_in_local", "redirect_uris"},
    "database": {"kind", "dialect"},
    "functions": {"enabled", "identity"},
    "storage": {"enabled"},
    "hosting": {"enabled", "access", "embedded_only"},
    "template": {"name"},
    "source": {"name", "type", "workspace_id", "item_id", "identity", "operations"},
}


class ManifestError(ValueError):
    """A manifest App Studio won't save or load; ``problems`` says why, in plain words."""

    def __init__(self, problems: list[str]):
        super().__init__(" ".join(problems))
        self.problems = problems


def new(name: str, app_id: str) -> dict[str, Any]:
    """A manifest for a new app with nothing turned on but Fabric sign-in, seen only inside the organization."""
    return {
        "manifest": MANIFEST_VERSION,
        "identity": {"id": app_id, "name": name, "version": "1.0.0", "description": ""},
        "audience": "internal",
        "workspace_kind": "unknown",
        "auth": {"enabled": True, "fabric_sso": True, "external_entra_exchange": False, "email_sign_in_local": False,
                 "redirect_uris": []},
        "database": {"kind": "none", "dialect": None},
        "functions": {"enabled": False, "identity": None},
        "storage": {"enabled": False},
        "hosting": {"enabled": True, "access": "protected", "embedded_only": False},
        "sources": [],
        "template": {"name": None},
    }


def _fields(where: str, value: Any, kind: str, problems: list[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        problems.append(f"{where or 'The manifest'} must be a set of named settings.")
        return {}
    extra = sorted(str(k) for k in value if k not in _FIELDS[kind])
    missing = sorted(_FIELDS[kind] - set(value))
    if extra:
        problems.append(f"{where or 'The manifest'} has settings App Studio doesn't know: {', '.join(extra[:10])}.")
    if missing:
        problems.append(f"{where or 'The manifest'} is missing {', '.join(missing)}.")
    return value


def _flag(where: str, value: Any, problems: list[str]) -> None:
    if not isinstance(value, bool):
        problems.append(f"{where} must be true or false.")


def _choice(where: str, value: Any, allowed: tuple[str, ...], problems: list[str], optional: bool = False) -> None:
    if optional and value is None:
        return
    if value not in allowed:
        problems.append(f"{where} must be one of: {', '.join(allowed)}.")


def _utf8(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:  # a lone surrogate, which JSON's \ud800 escape can carry
        return False
    return True


def _secrets(value: Any, path: str, problems: list[str]) -> None:
    """Refuse anything credential-shaped anywhere in the manifest, by field name or by its text."""
    if isinstance(value, dict):
        for k, v in value.items():
            if redact.secret_key(k):
                problems.append(f"{path}{k} looks like a secret. Secrets never go in the manifest.")
            _secrets(v, f"{path}{k}.", problems)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _secrets(v, f"{path}{i}.", problems)
    elif isinstance(value, str) and not _utf8(value):
        problems.append(f"{path.rstrip('.')} holds text that can't be saved as UTF-8.")
    elif isinstance(value, str) and redact.secrets(value) != value:
        problems.append(f"{path.rstrip('.')} holds text that looks like a secret. Secrets never go in the manifest.")


def validate(manifest: Any) -> list[str]:
    """Every problem with ``manifest``, or an empty list when App Studio can save and load it."""
    problems: list[str] = []
    m = _fields("", manifest, "", problems)
    if not m:
        return problems
    if type(m.get("manifest")) is not int or m.get("manifest") != MANIFEST_VERSION:  # true == 1 in Python
        problems.append(f"This manifest is version {m.get('manifest')!r}; App Studio reads version {MANIFEST_VERSION}.")
    ident = _fields("identity", m.get("identity"), "identity", problems)
    if ident:
        if not isinstance(ident.get("id"), str) or not _ID.fullmatch(ident["id"]):
            problems.append("identity.id must be lowercase letters, digits and dashes, up to 63 characters.")
        if not isinstance(ident.get("name"), str) or not _NAME.fullmatch(ident["name"]):
            problems.append("identity.name must be 1 to 100 letters, digits, spaces, dots, dashes or underscores.")
        if not isinstance(ident.get("version"), str) or not _VERSION.fullmatch(ident["version"]):
            problems.append("identity.version must be a version like 1.0.0.")
        if not isinstance(ident.get("description"), str) or len(ident["description"]) > TEXT_LIMIT:
            problems.append(f"identity.description must be text of up to {TEXT_LIMIT} characters.")
    _choice("audience", m.get("audience"), AUDIENCES, problems)
    _choice("workspace_kind", m.get("workspace_kind"), WORKSPACE_KINDS, problems)
    auth = _fields("auth", m.get("auth"), "auth", problems)
    for key in ("enabled", "fabric_sso", "external_entra_exchange", "email_sign_in_local"):
        if key in auth:
            _flag(f"auth.{key}", auth[key], problems)
    uris = auth.get("redirect_uris", [])
    if not isinstance(uris, list) or len(uris) > MAX_REDIRECTS or \
            not all(isinstance(u, str) and _REDIRECT.fullmatch(u) for u in uris):
        problems.append(f"auth.redirect_uris must be up to {MAX_REDIRECTS} http or https addresses.")
    db = _fields("database", m.get("database"), "database", problems)
    if db:
        _choice("database.kind", db.get("kind"), DATABASES, problems)
        _choice("database.dialect", db.get("dialect"), DIALECTS, problems, optional=True)
    fn = _fields("functions", m.get("functions"), "functions", problems)
    if fn:
        _flag("functions.enabled", fn.get("enabled"), problems)
        _choice("functions.identity", fn.get("identity"), IDENTITIES, problems, optional=True)
    st = _fields("storage", m.get("storage"), "storage", problems)
    if st:
        _flag("storage.enabled", st.get("enabled"), problems)
    host = _fields("hosting", m.get("hosting"), "hosting", problems)
    if host:
        _flag("hosting.enabled", host.get("enabled"), problems)
        _flag("hosting.embedded_only", host.get("embedded_only"), problems)
        _choice("hosting.access", host.get("access"), HOSTING_ACCESS, problems)
    tpl = _fields("template", m.get("template"), "template", problems)
    if tpl and tpl.get("name") is not None and not (isinstance(tpl["name"], str) and _ID.fullmatch(tpl["name"])):
        problems.append("template.name must be a template id like universal-app.")
    sources = m.get("sources")
    if not isinstance(sources, list) or len(sources) > MAX_SOURCES:
        problems.append(f"sources must be a list of up to {MAX_SOURCES} data sources.")
        sources = []
    names: set[str] = set()
    for i, src in enumerate(sources):
        where = f"sources.{i}"
        s = _fields(where, src, "source", problems)
        if not s:
            continue
        name = s.get("name")
        if not isinstance(name, str) or not _SOURCE_NAME.fullmatch(name):
            problems.append(f"{where}.name must start with a letter and use letters, digits, - or _.")
        elif name.lower() in names:
            problems.append(f"Two sources are called {name}.")
        else:
            names.add(name.lower())
        stype = s.get("type")
        kind = SOURCE_TYPES.get(stype) if isinstance(stype, str) else None
        if kind is None:
            problems.append(f"{where}.type must be one of: {', '.join(SOURCE_TYPES)}.")
        for key in ("workspace_id", "item_id"):
            if not isinstance(s.get(key), str) or not _GUID.fullmatch(s[key]):
                problems.append(f"{where}.{key} must be a Fabric id (a GUID).")
        _choice(f"{where}.identity", s.get("identity"), IDENTITIES, problems)
        ops = s.get("operations")
        if not isinstance(ops, list) or not ops or not all(isinstance(o, str) for o in ops):
            problems.append(f"{where}.operations must list at least one operation.")
        elif kind is not None and not set(ops) <= kind[1]:
            problems.append(f"{where} allows {', '.join(sorted(set(ops) - kind[1]))}, which a {s['type']} source can't do.")
    _secrets(m, "", problems)
    return problems


def dumps(manifest: dict[str, Any]) -> str:
    """The manifest as the text of kratosforge-app.json; refuses one with any problem."""
    problems = validate(manifest)
    if problems:
        raise ManifestError(problems)
    return json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def loads(text: str) -> dict[str, Any]:
    """A manifest from the text of kratosforge-app.json; refuses one that is too large or has any problem."""
    if len(text.encode("utf-8", "surrogatepass")) > MAX_BYTES:
        raise ManifestError([f"The manifest is larger than {MAX_BYTES // 1000} KB, so it wasn't read."])
    try:
        manifest = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ManifestError([f"The manifest isn't valid JSON ({type(exc).__name__})."]) from None
    problems = validate(manifest)
    if problems:
        raise ManifestError(problems)
    return copy.deepcopy(manifest)
