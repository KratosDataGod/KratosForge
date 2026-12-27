"""Read an existing Rayfin project into an app manifest (WR-771). Reading only: nothing in the folder changes.

The project's ``rayfin/rayfin.yml`` says which services the app uses; ``rayfin-template.yml`` names the
template it came from. Both are YAML written by people and AI agents, so they are read as data only:
``yaml.safe_load`` rules, no anchors or aliases, no merge keys, no key given twice, at most 256 KB and 32
levels deep. Files are read only inside the chosen folder; a link that leads out of it is refused.

What the manifest can't hold is reported, never copied: a value that looks like a secret, a connector of
a kind App Studio doesn't know, a setting with an unexpected value. The person sees each as a finding
with the file and the setting it came from (never the value).
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

import yaml

from .. import redact
from . import manifest as mf

MAX_FILE = 256_000
MAX_DEPTH = 32
RAYFIN_YML = Path("rayfin") / "rayfin.yml"
TEMPLATE_YML = Path("rayfin-template.yml")
_MERGE = "tag:yaml.org,2002:merge"


class ProjectError(ValueError):
    """The folder can't be read as a Rayfin project; nothing was changed."""


class _Loader(yaml.SafeLoader):
    """SafeLoader that refuses a key given twice in one mapping (PyYAML keeps the last silently)."""

    def construct_mapping(self, node: Any, deep: bool = False) -> dict[Any, Any]:
        seen: set[Any] = set()
        for key_node, _ in node.value:
            if key_node.tag == _MERGE:
                raise ProjectError(f"line {key_node.start_mark.line + 1} uses a YAML merge key (<<), which App Studio doesn't read.")
            key = self.construct_object(key_node, deep=True)
            try:
                twice = key in seen
            except TypeError:
                raise ProjectError(f"line {key_node.start_mark.line + 1} has a key that isn't text.") from None
            if twice:
                raise ProjectError(f"line {key_node.start_mark.line + 1} gives {key!r} a second time.")
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _Loader.construct_mapping)


def _inside(root: Path, rel: Path) -> Path | None:
    """``root / rel`` when it is a file whose real path stays inside ``root``; None when it isn't there."""
    path = root / rel
    if not path.exists() and not path.is_symlink():
        return None
    real = path.resolve()
    if not real.is_relative_to(root.resolve()):
        raise ProjectError(f"{rel.as_posix()} leads outside the project folder, so it wasn't read.")
    if not real.is_file():
        raise ProjectError(f"{rel.as_posix()} isn't a file.")
    return real


def load_yaml(path: Path, label: str) -> Any:
    """The data in one YAML file, read as data only (see the module's rules)."""
    with path.open("rb") as fh:  # never more than the limit in memory, however large the file is
        raw = fh.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise ProjectError(f"{label} is larger than {MAX_FILE // 1000} KB, so it wasn't read.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ProjectError(f"{label} isn't UTF-8 text.") from None
    try:
        depth = 0
        for event in yaml.parse(text, Loader=yaml.SafeLoader):
            if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None):
                raise ProjectError(f"{label} uses YAML anchors or aliases, which App Studio doesn't read.")
            if isinstance(event, (yaml.MappingStartEvent, yaml.SequenceStartEvent)):
                depth += 1
                if depth > MAX_DEPTH:
                    raise ProjectError(f"{label} is nested more than {MAX_DEPTH} levels deep.")
            elif isinstance(event, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
                depth -= 1
        return yaml.load(text, Loader=_Loader)  # noqa: S506 - _Loader is a SafeLoader
    except ProjectError as exc:
        if str(exc).startswith(label):
            raise
        raise ProjectError(f"{label}: {exc}") from None
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" near line {mark.line + 1}" if mark is not None else ""
        raise ProjectError(f"{label} isn't valid YAML{where}.") from None
    except (ValueError, TypeError, AttributeError):  # a tagged or dated value PyYAML can't build, e.g. 2024-02-30
        raise ProjectError(f"{label} has a value App Studio can't read, such as a date that doesn't exist.") from None


def _section(data: Any, key: str) -> dict[str, Any]:
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, dict) else {}


def _finding(findings: list[dict[str, str]], fid: str, level: str, text: str) -> None:
    findings.append({"id": fid, "level": level, "text": text})


def _bool(value: Any, where: str, findings: list[dict[str, str]], default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    _finding(findings, "import.not-a-flag", "warning", f"{where} isn't true or false; App Studio read it as {default}.")
    return default


def _app_id(value: Any, folder: Path) -> str:
    """The app's id: rayfin.yml's ``id`` when it is a usable id, else one made from the folder's name."""
    if isinstance(value, str) and mf._ID.fullmatch(value):
        return value
    made = "".join(c if c.isalnum() else "-" for c in folder.name.lower()).strip("-")[:63]
    return made if made and mf._ID.fullmatch(made) else "fabric-app"


def _sources(connectors: Any, findings: list[dict[str, str]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if connectors is None:
        return out
    if not isinstance(connectors, list):
        _finding(findings, "import.connectors", "warning", "rayfin.yml's connectors section isn't a list, so no sources were read.")
        return out
    for i, c in enumerate(connectors):
        where = f"connectors[{i}]"
        if len(out) == mf.MAX_SOURCES:
            _finding(findings, "import.connector-count", "warning",
                     f"rayfin.yml has more than {mf.MAX_SOURCES} connectors; only the first {mf.MAX_SOURCES} were kept.")
            break
        if not isinstance(c, dict):
            _finding(findings, "import.connector", "warning", f"{where} isn't a connector, so it was left out.")
            continue
        ctype = c.get("type")
        if not isinstance(ctype, str) or ctype not in mf.SOURCE_TYPES:
            _finding(findings, "import.connector-type", "warning",
                     f"{where} is a kind of connector App Studio doesn't know yet, so it was left out.")
            continue
        config = _section(c, "config")
        auth = _section(c, "auth")
        ops_value = c.get("operations")
        ops: list[Any] = ops_value if isinstance(ops_value, list) else []
        source = {
            "name": c.get("name"),
            "type": ctype,
            "workspace_id": config.get("workspaceId"),
            "item_id": config.get("itemId"),
            # SQL connectors default to the app's identity (CLI 1.36.2); semantic models are delegated only
            "identity": auth.get("type") or ("delegated" if ctype == "fabric-semanticmodel" else "application"),
            "operations": [o.get("name") if isinstance(o, dict) else o for o in ops],
        }
        problems = [p for p in mf.validate({**_empty(), "sources": [source]}) if p.startswith("sources.0")]
        if isinstance(source["name"], str) and source["name"].lower() in {s["name"].lower() for s in out}:
            problems.append("another connector has the same name.")
        if problems:
            _finding(findings, "import.connector-invalid", "warning",
                     f"{where} was left out: " + " ".join(p.replace("sources.0", "it", 1) for p in problems))
            continue
        out.append(source)
    return out


def _empty() -> dict[str, Any]:
    return mf.new("app", "app")


def _no_secrets(data: Any, path: str, label: str, findings: list[dict[str, str]]) -> None:
    """A finding for each setting in ``data`` that looks like it holds a secret (named, never shown)."""
    if isinstance(data, dict):
        for k, v in data.items():
            if redact.secret_key(k) and isinstance(v, (str, int, float)) and not isinstance(v, bool) and v != "":
                _finding(findings, "import.secret", "error",
                         f"{label} has a secret written into {path}{k}. Move it to `rayfin secret set` and remove it from the file.")
            else:
                _no_secrets(v, f"{path}{k}.", label, findings)
    elif isinstance(data, list):
        for i, v in enumerate(data):
            _no_secrets(v, f"{path}{i}.", label, findings)
    elif isinstance(data, str) and redact.secrets(data) != data:
        _finding(findings, "import.secret", "error",
                 f"{label} has text that looks like a secret in {path.rstrip('.')}. Remove it from the file.")


def read_project(folder: str | Path) -> dict[str, Any]:
    """``{manifest, findings, files}`` for the Rayfin project in ``folder``. ``files`` are the files read,
    relative to the folder. Raises ProjectError when the folder isn't a readable Rayfin project."""
    root = Path(folder)
    if not root.is_absolute() or not root.is_dir():
        raise ProjectError("Pick the folder that holds the app (the one with a rayfin folder in it).")
    findings: list[dict[str, str]] = []
    yml_path = _inside(root, RAYFIN_YML)
    if yml_path is None:
        raise ProjectError("That folder has no rayfin/rayfin.yml, so it isn't a Rayfin project.")
    data = load_yaml(yml_path, "rayfin.yml")
    if not isinstance(data, dict):
        raise ProjectError("rayfin.yml isn't a set of named settings.")
    files = [RAYFIN_YML.as_posix()]
    _no_secrets(data, "", "rayfin.yml", findings)

    services = _section(data, "services")
    known = {"auth", "data", "functions", "storage", "staticHosting"}
    for service in sorted(str(k) for k in services if k not in known):
        _finding(findings, "import.service", "warning", f"rayfin.yml turns on a service App Studio doesn't know yet ({service[:40]}).")

    auth = _section(services, "auth")
    fabric = _section(auth, "fabric")
    password = _section(auth, "password")
    redirects_value = auth.get("allowedRedirectUris")
    redirects: list[Any] = redirects_value if isinstance(redirects_value, list) else []
    good_redirects = [u for u in redirects if isinstance(u, str) and mf._REDIRECT.fullmatch(u)]
    if len(good_redirects) != len(redirects):
        _finding(findings, "import.redirect", "warning", "Some of rayfin.yml's allowedRedirectUris aren't plain web addresses, so they were left out.")
    if len(good_redirects) > mf.MAX_REDIRECTS:
        _finding(findings, "import.redirect-count", "warning",
                 f"rayfin.yml allows more than {mf.MAX_REDIRECTS} redirect addresses; only the first {mf.MAX_REDIRECTS} were kept.")
        good_redirects = good_redirects[: mf.MAX_REDIRECTS]

    db = _section(services, "data")
    db_on = _bool(db.get("enabled"), "services.data.enabled", findings)
    dialect = db.get("dialect")
    if dialect is not None and dialect not in mf.DIALECTS:
        _finding(findings, "import.dialect", "warning", "services.data.dialect isn't mssql or postgresql, so it was left out.")
        dialect = None

    fn = _section(services, "functions")
    fn_on = _bool(fn.get("enabled"), "services.functions.enabled", findings)
    fn_identity = _section(fn, "auth").get("type")
    if fn_identity is not None and fn_identity not in mf.IDENTITIES:
        _finding(findings, "import.functions-identity", "warning", "services.functions.auth.type isn't one App Studio knows, so it was left out.")
        fn_identity = None

    host = _section(services, "staticHosting")
    access = host.get("assetAccess", "protected")
    if access not in mf.HOSTING_ACCESS:
        _finding(findings, "import.asset-access", "warning", "services.staticHosting.assetAccess isn't protected or public; App Studio read it as protected.")
        access = "protected"
    host_on = _bool(host.get("enabled"), "services.staticHosting.enabled", findings)

    given = data.get("name")
    name: str = given if isinstance(given, str) and mf._NAME.fullmatch(given) else root.name[:100]
    if not mf._NAME.fullmatch(name):
        name = "Fabric app"
    version = data.get("version") if isinstance(data.get("version"), str) and mf._VERSION.fullmatch(data["version"]) else "1.0.0"
    if given is not None and name != given:
        _finding(findings, "import.name", "warning", f"rayfin.yml's name can't be used as an app name, so App Studio calls it {name}.")
    app_id = _app_id(data.get("id"), root)
    if data.get("id") is not None and app_id != data.get("id"):
        _finding(findings, "import.id", "warning", f"rayfin.yml's id can't be used as an app id, so App Studio uses {app_id}.")
    manifest = mf.new(name, app_id)
    manifest["identity"]["version"] = version
    # rayfin.yml doesn't say who the app is for; public hosting is the one fact that does
    manifest["audience"] = "public" if host_on and access == "public" else "internal"
    manifest["auth"] = {
        "enabled": _bool(auth.get("enabled"), "services.auth.enabled", findings),
        "fabric_sso": _bool(fabric.get("enabled"), "services.auth.fabric.enabled", findings),
        "external_entra_exchange": _bool(fabric.get("externalEntraExchange"), "services.auth.fabric.externalEntraExchange", findings),
        "email_sign_in_local": _bool(password.get("enabled"), "services.auth.password.enabled", findings),
        "redirect_uris": good_redirects,
    }
    manifest["database"] = {"kind": "app-database" if db_on else "none", "dialect": dialect}
    manifest["functions"] = {"enabled": fn_on, "identity": fn_identity}
    manifest["storage"] = {"enabled": _bool(_section(services, "storage").get("enabled"), "services.storage.enabled", findings)}
    embedded = _section(host, "embedded")
    manifest["hosting"] = {"enabled": host_on, "access": access,
                           "embedded_only": _bool(embedded.get("only"), "services.staticHosting.embedded.only", findings)}
    manifest["sources"] = _sources(data.get("connectors"), findings)
    _finding(findings, "import.audience", "info",
             f"Audience set to {manifest['audience']} from the hosting setting. Change it if the app is for someone else.")

    tpl_path = _inside(root, TEMPLATE_YML)
    if tpl_path is not None:
        tpl = load_yaml(tpl_path, "rayfin-template.yml")
        files.append(TEMPLATE_YML.as_posix())
        tname = _section(tpl, "metadata").get("name")
        if isinstance(tname, str) and mf._ID.fullmatch(tname):
            manifest["template"]["name"] = tname

    problems = mf.validate(manifest)
    if problems:  # every value above was checked, so this is a bug here, not in the project
        raise ProjectError("App Studio couldn't build a manifest from this project: " + " ".join(problems))
    return {"manifest": manifest, "findings": findings, "files": files, "static_folder": _static_folder(host)}


def _static_folder(host: dict[str, Any]) -> str | None:
    """The built site's folder relative to the project (staticHosting path + folder), when it stays inside it."""
    parts = [host.get("path") or ".", host.get("folder") or "."]
    if not all(isinstance(p, str) and len(p) < 260 and "\0" not in p for p in parts):
        return None
    rel = Path(*parts)
    # rooted ("/abs", "\\abs", "C:x") on any OS: Windows calls "/abs" relative but it leaves the project
    if rel.anchor or any(PureWindowsPath(p).anchor or PurePosixPath(p).root for p in parts) or ".." in PureWindowsPath(*parts).parts:
        return None
    return rel.as_posix()
