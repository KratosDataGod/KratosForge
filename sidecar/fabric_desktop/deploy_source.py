"""Read a repository folder in Fabric Git / fabric-cicd format and apply its parameter.yml (PB-041, WR-528).

The source side of the deployment preview. A repository that Fabric Git syncs, or that fabric-cicd deploys
from, holds one folder per item (``Name.Type/``) with a ``.platform`` file naming the item's type, display
name and logical id, and the item's definition files beside it. Environment differences live in a
``parameter.yml`` at the root of that folder, keyed by environment name (fabric-cicd 1.5.0's format).

This module reads files on this PC only. It never writes, never runs anything from the repository and
never calls Fabric: the target workspace's id, name and items come in as plain values (``Target``).

What it supports of parameter.yml: ``find_replace`` (``find_value``, where a regex replaces its capture group 1 as fabric-cicd does, ``replace_value``, ``is_regex``,
``ignore_case``, ``item_type``, ``item_name``, ``file_path``), ``key_value_replace`` (``find_key`` as a
JSONPath, on files whose content is JSON; YAML files are reported, not changed of names, indexes, ``*`` and ``..``), ``extend`` (one level), the ``_ALL_`` environment key and the
tokens ``$workspace.$id``, ``$workspace.$name`` and ``$items.<Type>.<Name>.$id``. Everything else it meets
(``spark_pool``, ``semantic_model_binding``, ``$ENV:``, other ``$items`` attributes, JSONPath filters) is
reported as not applied, never silently skipped.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from . import artifacts

MAX_ITEMS = 1000  # Fabric's own limit of items in a workspace connected to Git
MAX_FILES_PER_ITEM = 1000
MAX_FILE_BYTES = 25 * 1024 * 1024  # Fabric Git's file size limit
MAX_TOTAL_BYTES = 512 * 1024 * 1024
MAX_PARAMETER_BYTES = 1024 * 1024
MAX_PATTERN = 500  # characters in a find_value or find_key
MAX_RULES = 500
REGEX_SECONDS = 20.0  # each regex rule runs in its own process and is stopped after this
REGEX_TOTAL_SECONDS = 60.0  # all regex rules of one preview together; the rest are skipped and reported
PARAMETER_FILES = ("parameter.yml", "parameter.yaml")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
NOT_APPLIED_SECTIONS = ("spark_pool", "semantic_model_binding")
KNOWN_SECTIONS = {"find_replace", "key_value_replace", "extend", *NOT_APPLIED_SECTIONS}
ALL_ENVS = "_ALL_"

# A quantified group that itself holds a quantifier, such as (a+)+ or (\w*)*: a fast first refusal of the
# commonest pattern that makes re take exponential time. It can't catch every such pattern, so regex rules
# also run in a separate process with a time limit (_run_regex).
_NESTED_QUANTIFIER = re.compile(r"\((?:[^()\\]|\\.)*[*+}](?:[^()\\]|\\.)*\)\s*(?:[*+]|\{\d*,?\d*\})")
_TOKEN = re.compile(r"\$(?:workspace|items|ENV)\b[^\s\"',;)}\]]*")


class SourceError(ValueError):
    """The folder can't be read as a deployment source; the message says why in plain words."""


def _f(fid: str, level: str, text: str, fix: str = "", where: str = "") -> dict[str, str]:
    return {"id": fid, "level": level, "text": text, "fix": fix, "where": where}


@dataclass
class SourceItem:
    item_type: str
    name: str
    logical_id: str
    folder: str  # relative to the source root, posix
    files: dict[str, bytes] = field(default_factory=dict)  # relative to the item folder, posix, without .platform
    platform: bytes = b""
    supported: bool = True
    reason: str = ""
    complete: bool = True  # False when a file or folder in it couldn't be read: compared, it would look changed

    @property
    def key(self) -> tuple[str, str]:
        return (self.item_type, self.name)

    def summary(self) -> dict[str, Any]:
        return {"type": self.item_type, "name": self.name, "logical_id": self.logical_id, "folder": self.folder,
                "files": sorted(self.files), "supported": self.supported, "complete": self.complete, "reason": self.reason}


@dataclass
class Target:
    """What the preview knows about the target workspace, read from Fabric by the caller."""
    workspace_id: str
    workspace_name: str
    items: list[dict[str, Any]] = field(default_factory=list)  # Fabric's List Items rows: id, type, displayName


# ------------------------------------------------------------------ reading the folder


def _link(path: Path) -> bool:
    """A symbolic link or, on Windows, a junction: neither is followed."""
    try:
        return path.is_symlink() or path.is_junction()
    except OSError:
        return True


def _inside(root: Path, path: Path) -> bool:
    try:
        return path.resolve().is_relative_to(root.resolve())
    except (OSError, ValueError):  # ValueError: a NUL in the name, which no file can have
        return False


def _is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except (OSError, ValueError):  # a name too long for the file system, or with a NUL in it
        return False


def _under(base: Path, name: Any) -> str:
    """``name`` relative to ``base``, posix, for a finding; "" when it isn't under it (or there's no name)."""
    try:
        rel = Path(os.fsdecode(name)).relative_to(base).as_posix() if name else ""
    except (TypeError, ValueError):
        return ""
    return "" if rel == "." else rel


def source_root(repo: str | Path, folder: str = "") -> Path:
    """The folder to read: ``folder`` inside the repository ``repo``. Refuses one outside it."""
    base = Path(repo)
    if not base.is_absolute() or not base.is_dir():
        raise SourceError("Pick the repository folder on this PC.")
    if "\0" in folder:
        raise SourceError("The folder name isn't valid.")
    rel = PurePosixPath(folder.replace("\\", "/").strip("/"))
    if rel.is_absolute() or ".." in rel.parts:
        raise SourceError("The folder must be inside the repository.")
    root = base / rel if str(rel) not in ("", ".") else base
    if _link(root) or not root.is_dir() or not _inside(base, root):
        raise SourceError(f"There's no folder {folder!r} in the repository.")
    return root


def _platform(raw: bytes) -> tuple[str, str, str]:
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("not an object")
    meta = data.get("metadata")
    config = data.get("config")
    meta = meta if isinstance(meta, dict) else {}
    config = config if isinstance(config, dict) else {}
    kind, name, logical = meta.get("type"), meta.get("displayName"), config.get("logicalId", "")
    if not isinstance(kind, str) or not kind or not isinstance(name, str) or not name:
        raise ValueError("no type or displayName in metadata")
    return kind, name, logical if isinstance(logical, str) else ""


def read_source(root: Path) -> dict[str, Any]:
    """Every item folder under ``root``: ``{items: [SourceItem], findings}``. A folder is an item when it holds
    a ``.platform`` file; nothing inside an item is read as another item. Links are never followed."""
    items: list[SourceItem] = []
    findings: list[dict[str, str]] = []
    total = 0
    seen: dict[tuple[str, str], str] = {}

    def unlisted(exc: OSError) -> None:   # os.walk skips a folder it can't list; say so instead
        where = _under(root, exc.filename) or "(root)"
        findings.append(_f("source.unreadable-folder", "error", f"A folder can't be read ({exc.strerror or exc}), "
                           "so any items in it aren't in the preview.", "Check its permissions, then preview again.", where))

    for dirpath, dirnames, filenames in os.walk(root, onerror=unlisted, followlinks=False):
        here = Path(dirpath)
        rel = here.relative_to(root).as_posix()
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not _link(here / d))
        if ".platform" not in filenames:
            continue
        dirnames[:] = []  # an item's subfolders are its files, not more items
        where = rel if rel != "." else "(root)"
        if len(items) >= MAX_ITEMS:
            findings.append(_f("source.too-many", "error", f"More than {MAX_ITEMS} items, so the rest weren't read.",
                               "Pick a smaller folder.", where))
            break
        plat = here / ".platform"
        try:
            if _link(plat) or plat.stat().st_size > MAX_PARAMETER_BYTES:
                raise ValueError("a link or too large")
            platform_raw = plat.read_bytes()
            kind, name, logical = _platform(platform_raw)
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            findings.append(_f("source.platform", "error", f"The .platform file can't be read ({exc}).",
                               "Make it the JSON file Fabric Git writes, with metadata.type and metadata.displayName.",
                               f"{where}/.platform"))
            continue
        item = SourceItem(kind, name, logical, rel, platform=platform_raw)
        if here.name != f"{name}.{kind}":
            findings.append(_f("source.folder-name", "warning",
                               f"The folder is named {here.name!r} but .platform says {name}.{kind}.",
                               "KratosForge uses the name in .platform, as fabric-cicd does.", where))
        if item.key in seen:
            findings.append(_f("source.duplicate", "error", f"Two folders hold {kind} {name!r}.",
                               "Keep one of them.", f"{seen[item.key]} and {where}"))
            continue
        seen[item.key] = where
        cap = artifacts.capability(kind)
        if not cap.known or not cap.definition_api:
            item.supported = False
            item.reason = (cap.limits[0] if not cap.known else
                           f"Fabric's item definition API doesn't carry {cap.label}, so it can't be deployed from files.")
        count = 0
        unread: list[str] = []

        def missed(exc: OSError, base: Path = here, into: list[str] = unread) -> None:
            into.append(_under(base, exc.filename) or ".")

        for sub, subdirs, names in os.walk(here, onerror=missed, followlinks=False):
            subdirs[:] = sorted(d for d in subdirs if not d.startswith(".") and not _link(Path(sub) / d))
            for fname in sorted(names):
                path = Path(sub) / fname
                part = path.relative_to(here).as_posix()
                if part == ".platform":
                    continue
                if _link(path):
                    findings.append(_f("source.link", "warning", "A link was skipped.", "Put the file itself in the folder.",
                                       f"{rel}/{part}"))
                    continue
                count += 1
                if count > MAX_FILES_PER_ITEM:
                    findings.append(_f("source.item-files", "error", f"More than {MAX_FILES_PER_ITEM} files in one item.",
                                       "Remove files that aren't part of the item.", where))
                    break
                try:
                    size = path.stat().st_size
                    if size > MAX_FILE_BYTES:
                        findings.append(_f("source.file-size", "error", "The file is over 25 MB, Fabric Git's limit.",
                                           "Keep large files out of the item.", f"{rel}/{part}"))
                        continue
                    total += size
                    if total > MAX_TOTAL_BYTES:
                        raise SourceError("The folder holds over 512 MB of item files. Pick a smaller folder.")
                    item.files[part] = path.read_bytes()
                except OSError:   # locked by another program, or no permission
                    unread.append(part)
            if count > MAX_FILES_PER_ITEM:
                break
        if unread:
            item.complete = False
            item.reason = (f"{len(unread)} of its files or folders can't be read, so it wasn't compared. Close any program "
                           "using them, or check their permissions, then preview again.")
            for part in unread[:20]:
                findings.append(_f("source.unreadable", "error", "This file or folder can't be read, so its item wasn't compared.",
                                   "Close any program using it, or check its permissions, then preview again.",
                                   f"{rel}/{part}" if part != "." else rel))
        items.append(item)
    if not items and not findings:
        findings.append(_f("source.empty", "error", "No item folders here (folders with a .platform file).",
                           "Pick the folder Fabric Git syncs, or the one fabric-cicd deploys from."))
    items.sort(key=lambda i: (i.item_type.lower(), i.name.lower()))
    return {"items": items, "findings": findings}


# ------------------------------------------------------------------ parameter.yml


class _YamlError(ValueError):
    """parameter.yml isn't YAML KratosForge reads."""


def _read_yaml(path: Path) -> Any:
    """A SafeLoader that refuses anchors and aliases, so a small file can't expand into a huge one. PyYAML is
    imported here, not at start-up: the engine starts and answers without it (test_optional_packages)."""
    import yaml

    class _NoAliasLoader(yaml.SafeLoader):
        def compose_node(self, parent: Any, index: Any) -> Any:
            if self.check_event(yaml.AliasEvent):
                raise yaml.YAMLError("aliases (*name) aren't supported in parameter.yml")
            return super().compose_node(parent, index)

    if _link(path):
        raise ValueError("it's a link")
    if path.stat().st_size > MAX_PARAMETER_BYTES:
        raise ValueError("it's over 1 MB")
    try:
        return yaml.load(path.read_text(encoding="utf-8-sig"), Loader=_NoAliasLoader)  # noqa: S506 - a SafeLoader without aliases
    except yaml.YAMLError as exc:
        raise _YamlError(str(exc)) from None


def _utf8(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _as_list(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return list(value)
    raise ValueError("must be text or a list of text")


@dataclass
class Rule:
    kind: str  # find_replace | key_value_replace
    index: int
    find: str
    replace: str | None  # None: no value for this environment
    is_regex: bool = False
    ignore_case: bool = False
    item_type: list[str] | None = None
    item_name: list[str] | None = None
    file_path: list[str] | None = None
    source: str = "parameter.yml"

    @property
    def label(self) -> str:
        return f"{self.kind} #{self.index + 1}"


def _replace_for(raw: Any, environment: str) -> str | None:
    if not isinstance(raw, dict):
        raise ValueError("replace_value must map environments to values")
    if ALL_ENVS in raw:
        if len(raw) != 1:
            raise ValueError("_ALL_ must be the only key in replace_value")
        value = raw[ALL_ENVS]
    elif environment in raw:
        value = raw[environment]
    else:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError(f"the value for {environment} must be text")
    return str(value)


def load_parameters(root: Path, environment: str) -> dict[str, Any]:
    """The rules of ``root``'s parameter.yml for ``environment``: ``{file, rules: [Rule], findings}``.
    No parameter file is fine: items deploy as they are."""
    findings: list[dict[str, str]] = []
    path = next((root / n for n in PARAMETER_FILES if (root / n).is_file()), None)
    if path is None:
        return {"file": None, "rules": [], "findings": findings}
    try:
        import yaml  # noqa: F401 - only checks PyYAML is there; _read_yaml imports it for use
    except ImportError:
        findings.append(_f("param.pyyaml-missing", "error",
                           f"{path.name} can't be read here, because this engine is missing the PyYAML package.",
                           "Reinstall KratosForge to restore it.", path.name))
        return {"file": path.name, "rules": [], "findings": findings}
    try:
        doc = _read_yaml(path)
    except RecursionError:
        findings.append(_f("param.read", "error", f"{path.name} is nested too deeply to read.", "Fix the YAML.", path.name))
        return {"file": path.name, "rules": [], "findings": findings}
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        findings.append(_f("param.read", "error", f"{path.name} can't be read: {exc}.", "Fix the YAML.", path.name))
        return {"file": path.name, "rules": [], "findings": findings}
    if doc is None:
        doc = {}
    if not isinstance(doc, dict):
        findings.append(_f("param.shape", "error", f"{path.name} must be a mapping of sections.",
                           "Start it with find_replace:, key_value_replace: or extend:.", path.name))
        return {"file": path.name, "rules": [], "findings": findings}
    docs: list[tuple[str, dict[str, Any]]] = [(path.name, doc)]
    extend = doc.get("extend")
    if extend is not None:
        try:
            names = _as_list(extend) or []
        except ValueError:
            names = []
            findings.append(_f("param.extend", "error", "extend must list file names.", "Fix it in parameter.yml.", path.name))
        for name in names:
            rel = PurePosixPath(name.replace("\\", "/"))
            other = root / rel
            if "\0" in name or rel.is_absolute() or ".." in rel.parts or not _inside(root, other) or not _is_file(other):
                findings.append(_f("param.extend", "error", f"extend names {name!r}, which isn't a file in this folder.",
                                   "Name a file inside the folder.", path.name))
                continue
            try:
                more = _read_yaml(other)
            except RecursionError:
                findings.append(_f("param.read", "error", f"{name} is nested too deeply to read.", "Fix the YAML.", name))
                continue
            except (OSError, ValueError, UnicodeDecodeError) as exc:
                findings.append(_f("param.read", "error", f"{name} can't be read: {exc}.", "Fix the YAML.", name))
                continue
            if isinstance(more, dict):
                if "extend" in more:
                    findings.append(_f("param.extend-nested", "warning", f"{name} has its own extend, which isn't followed.",
                                       "List every file in the main parameter.yml.", name))
                docs.append((rel.as_posix(), more))
    rules: list[Rule] = []
    seen_envs: set[str] = set()
    for source, part in docs:
        for section in part:
            if section not in KNOWN_SECTIONS:
                findings.append(_f("param.unknown-section", "warning", f"{section} isn't a parameter.yml section KratosForge knows.",
                                   "Check the spelling against fabric-cicd's parameter.yml.", source))
        for section in NOT_APPLIED_SECTIONS:
            if part.get(section):
                findings.append(_f(f"param.{section}", "info", f"KratosForge doesn't apply {section} from parameter.yml yet.",
                                   "Those values stay as the source has them.", source))
        for kind in ("find_replace", "key_value_replace"):
            entries = part.get(kind)
            if entries is None:
                continue
            if not isinstance(entries, list):
                findings.append(_f("param.shape", "error", f"{kind} must be a list.", "Fix it in parameter.yml.", source))
                continue
            for i, entry in enumerate(entries):
                if len(rules) >= MAX_RULES:
                    findings.append(_f("param.too-many", "error", f"More than {MAX_RULES} rules, so the rest are ignored.",
                                       "Remove rules you don't need, or split the folder.", source))
                    break
                where = f"{source} · {kind} #{i + 1}"
                try:
                    if not isinstance(entry, dict):
                        raise ValueError("each rule must be a mapping")
                    find = entry.get("find_value" if kind == "find_replace" else "find_key")
                    if not isinstance(find, str) or not find:
                        raise ValueError("find_value is missing" if kind == "find_replace" else "find_key is missing")
                    if len(find) > MAX_PATTERN:
                        raise ValueError(f"the find text is over {MAX_PATTERN} characters")
                    raw = entry.get("replace_value")
                    if isinstance(raw, dict):
                        seen_envs.update(k for k in raw if isinstance(k, str))
                    rule = Rule(kind, i, find, _replace_for(raw, environment),
                                is_regex=entry.get("is_regex") in (True, "true", "True"),
                                ignore_case=entry.get("ignore_case") in (True, "true", "True"),
                                item_type=_as_list(entry.get("item_type")), item_name=_as_list(entry.get("item_name")),
                                file_path=_as_list(entry.get("file_path")), source=source)
                    if not all(_utf8(t) for t in (rule.find, rule.replace or "")):
                        raise ValueError("it holds a \\u escape that isn't a whole character (a lone surrogate, "
                                         "such as \\uD800), which can't be written to a file")
                    if rule.is_regex:
                        if _NESTED_QUANTIFIER.search(find):
                            raise ValueError("the pattern repeats a group that itself repeats, which can take hours to run")
                        try:
                            groups = re.compile(find).groups
                        except OverflowError:  # a{4294967296}: re.compile can't hold the count
                            raise ValueError("a repeat count in the pattern is too large") from None
                        if groups < 1:
                            raise ValueError("a regex find_value needs a capture group, because group 1 is the part that's replaced, as in fabric-cicd")
                except (ValueError, re.error) as exc:
                    findings.append(_f("param.rule", "error", f"This rule can't be used: {exc}.", "Fix it in parameter.yml.", where))
                    continue
                if rule.replace is None:
                    findings.append(_f("param.no-env", "warning", f"No value for {environment}, so this rule is skipped.",
                                       f"Add {environment} under replace_value, as fabric-cicd skips it too.", where))
                    continue
                rules.append(rule)
    if (rules or seen_envs) and environment not in seen_envs and ALL_ENVS not in seen_envs:
        findings.append(_f("param.env-missing", "warning", f"parameter.yml has no values for {environment}.",
                           f"Its environments are {', '.join(sorted(seen_envs)) or 'none'}. Check the environment's name.",
                           path.name))
    return {"file": path.name, "rules": rules, "findings": findings}


# ------------------------------------------------------------------ tokens


def resolve_tokens(value: str, target: Target, source_items: list[SourceItem],
                   escape: bool = False) -> tuple[str, list[str], list[str]]:
    """``value`` with its tokens replaced: ``(text, unresolved, pending)``. ``unresolved`` are tokens left as
    they are; ``pending`` are items that don't exist in the target yet, whose ids Fabric gives at deploy.
    ``escape`` puts each value in as regex text (re.escape), for a regex find_value: a name read from Fabric
    must never change the pattern that was checked."""
    unresolved: list[str] = []
    pending: list[str] = []
    by_key = {(str(i.get("type", "")).lower(), str(i.get("displayName", ""))): i for i in target.items}
    source_keys = {(i.item_type.lower(), i.name) for i in source_items}

    def one(match: re.Match[str]) -> str:
        got = _one(match.group(0))
        return re.escape(got) if escape and got != match.group(0) else got

    def _one(token: str) -> str:
        if token in ("$workspace.$id", "$workspace.id"):
            return target.workspace_id
        if token in ("$workspace.$name", "$workspace.name"):
            return target.workspace_name
        parts = token.split(".")
        if parts[0] == "$items" and len(parts) == 4 and parts[3] in ("$id", "id"):
            key = (parts[1].lower(), parts[2])
            found = by_key.get(key)
            if found and found.get("id"):
                return str(found["id"])
            if key in source_keys:
                pending.append(f"{parts[1]} {parts[2]}")
                return f"<id of {parts[1]} {parts[2]} after deploy>"
        unresolved.append(token)
        return token

    return _TOKEN.sub(one, value), unresolved, pending


# ------------------------------------------------------------------ JSONPath (names, indexes, *, ..)


_JP_STEP = re.compile(r"\.\.(?P<deep>[A-Za-z_][\w$-]*|\*)|\.(?P<name>[A-Za-z_$][\w$-]*|\*)"
                      r"|\[\s*(?:(?P<idx>-?\d+)|'(?P<sq>[^']*)'|\"(?P<dq>[^\"]*)\"|(?P<star>\*))\s*\]")


def parse_jsonpath(path: str) -> list[tuple[str, Any]]:
    """``$.a.b[0]['c d'][*]..e`` as steps ``(kind, value)``; filters and slices are refused."""
    if not path.startswith("$"):
        raise ValueError("a JSONPath starts with $")
    steps: list[tuple[str, Any]] = []
    pos = 1
    while pos < len(path):
        m = _JP_STEP.match(path, pos)
        if not m:
            raise ValueError(f"KratosForge doesn't read {path[pos:]!r} in a JSONPath (filters and slices aren't supported)")
        if m.group("deep") is not None:
            steps.append(("deep", m.group("deep")))
        elif m.group("name") is not None:
            steps.append(("any", None) if m.group("name") == "*" else ("key", m.group("name")))
        elif m.group("idx") is not None:
            steps.append(("idx", int(m.group("idx"))))
        elif m.group("star") is not None:
            steps.append(("any", None))
        else:
            steps.append(("key", m.group("sq") if m.group("sq") is not None else m.group("dq")))
        pos = m.end()
    if not steps:
        raise ValueError("the JSONPath names nothing")
    return steps


def _children(node: Any) -> list[tuple[Any, Any]]:
    if isinstance(node, dict):
        return list(node.items())
    if isinstance(node, list):
        return list(enumerate(node))
    return []


def _walk(node: Any, steps: list[tuple[str, Any]]) -> list[tuple[Any, Any]]:
    """(container, key) pairs the steps reach, so the caller can set the value."""
    holders: list[tuple[Any, Any]] = [(None, node)]  # (container, key) with None meaning the root value itself
    for kind, arg in steps:
        nxt: list[tuple[Any, Any]] = []
        for container, key in holders:
            cur = node if container is None else container[key]
            if kind == "key" and isinstance(cur, dict) and arg in cur:
                nxt.append((cur, arg))
            elif kind == "idx" and isinstance(cur, list) and -len(cur) <= arg < len(cur):
                nxt.append((cur, arg if arg >= 0 else len(cur) + arg))
            elif kind == "any":
                nxt.extend((cur, k) for k, _ in _children(cur))
            elif kind == "deep":
                stack = [cur]
                while stack:
                    here = stack.pop()
                    for k, v in _children(here):
                        if arg == "*" or (isinstance(here, dict) and k == arg):
                            nxt.append((here, k))
                        if isinstance(v, (dict, list)):
                            stack.append(v)
        holders = nxt
    return [(c, k) for c, k in holders if c is not None]


# ------------------------------------------------------------------ applying the rules


def _matches(rule: Rule, item: SourceItem, rel_file: str) -> bool:
    if rule.item_type is not None and item.item_type not in rule.item_type:
        return False
    if rule.item_name is not None and item.name not in rule.item_name:
        return False
    if rule.file_path is not None:
        full = f"{item.folder}/{rel_file}" if item.folder not in ("", ".") else rel_file
        if not any(fnmatch.fnmatchcase(full, p.replace("\\", "/").lstrip("./")) or fnmatch.fnmatchcase(rel_file, p)
                   for p in rule.file_path):
            return False
    return True


def apply_parameters(items: list[SourceItem], rules: list[Rule], target: Target) -> dict[str, Any]:
    """Apply ``rules`` to copies of the items' files: ``{items, replacements, findings}``. Each replacement
    names its rule, item, file, what was found and what was put in. A rule that changed nothing is a warning."""
    findings: list[dict[str, str]] = []
    replacements: list[dict[str, Any]] = []
    out = [SourceItem(i.item_type, i.name, i.logical_id, i.folder, dict(i.files), i.platform, i.supported, i.reason, i.complete)
           for i in items]
    regex_left = REGEX_TOTAL_SECONDS
    skipped: list[str] = []
    for rule in rules:
        assert rule.replace is not None
        if rule.kind == "find_replace" and rule.is_regex and regex_left <= 0:
            skipped.append(rule.label)
            continue
        value, unresolved, pending = resolve_tokens(rule.replace, target, items)
        for token in sorted(set(unresolved)):
            findings.append(_f("param.token", "info" if token.startswith("$ENV") else "warning",
                               f"KratosForge doesn't resolve {token} yet, so it's put in as written.",
                               "Use $workspace.$id, $workspace.$name or $items.<Type>.<Name>.$id.",
                               f"{rule.source} · {rule.label}"))
        for name in sorted(set(pending)):
            findings.append(_f("param.pending-item", "info", f"{name} isn't in {target.workspace_name} yet, so its id is set when it's deployed.",
                               "", f"{rule.source} · {rule.label}"))
        hits = 0
        yaml_files: set[str] = set()
        if rule.kind == "find_replace":
            find, _, _ = resolve_tokens(rule.find, target, items, escape=rule.is_regex)
            texts: dict[tuple[int, str], str] = {}
            for i, item in enumerate(out):
                for rel_file, raw in item.files.items():
                    if _matches(rule, item, rel_file):
                        try:
                            texts[(i, rel_file)] = raw.decode("utf-8")
                        except UnicodeDecodeError:
                            continue  # a binary file: nothing to replace
            if rule.is_regex:
                try:
                    re.compile(find)
                except re.error as exc:
                    findings.append(_f("param.rule", "error", f"This regex can't be applied: {exc}.",
                                       "Fix it in parameter.yml.", f"{rule.source} · {rule.label}"))
                    continue
                started = time.monotonic()
                try:
                    changed = _run_regex(find, rule.ignore_case, value, texts, min(REGEX_SECONDS, regex_left))
                except RegexFailed as exc:
                    findings.append(_f("param.rule", "error", f"This regex can't be applied: {exc}.",
                                       "Fix it in parameter.yml.", f"{rule.source} · {rule.label}"))
                    continue
                except RegexTimeout:
                    findings.append(_f("param.regex-timeout", "error",
                                       "This regex ran too long, so it was stopped and nothing was replaced.",
                                       "Simplify the pattern, or narrow it with item_type, item_name or file_path.",
                                       f"{rule.source} · {rule.label}"))
                    continue
                finally:
                    regex_left -= time.monotonic() - started
            else:
                pattern = re.compile(re.escape(find), re.IGNORECASE if rule.ignore_case else 0)
                changed = {}
                literal = value.replace("\\", "\\\\")  # a plain find puts the value in as it is
                for key, text in texts.items():
                    new, n = pattern.subn(literal, text)
                    if n:
                        changed[key] = (new, n)
            for (i, rel_file), (new, n) in sorted(changed.items()):
                item = out[i]
                item.files[rel_file] = new.encode("utf-8")
                hits += n
                replacements.append({"rule": rule.label, "source": rule.source, "kind": rule.kind,
                                     "item": f"{item.name}.{item.item_type}", "file": rel_file,
                                     "find": rule.find, "replace": value, "count": n})
        else:
            try:
                steps = parse_jsonpath(rule.find)
            except ValueError as exc:
                findings.append(_f("param.jsonpath", "error", f"{exc}.", "Use names, [index], [*] and .. only.",
                                   f"{rule.source} · {rule.label}"))
                continue
            for item in out:
                for rel_file, raw in list(item.files.items()):
                    if not _matches(rule, item, rel_file):
                        continue
                    try:
                        doc = json.loads(raw.decode("utf-8-sig"))
                    except (UnicodeDecodeError, ValueError, RecursionError):
                        if rel_file.lower().endswith((".yml", ".yaml")):
                            yaml_files.add(f"{item.folder}/{rel_file}")
                        continue
                    if not isinstance(doc, (dict, list)):
                        continue
                    n = 0
                    for container, key in _walk(doc, steps):
                        if container[key] != value:
                            container[key] = value
                        n += 1
                    if n:
                        item.files[rel_file] = (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                        hits += n
                        replacements.append({"rule": rule.label, "source": rule.source, "kind": rule.kind,
                                             "item": f"{item.name}.{item.item_type}", "file": rel_file,
                                             "find": rule.find, "replace": value, "count": n})
        if rule.kind == "key_value_replace" and yaml_files:
            findings.append(_f("param.yaml-files", "info", "KratosForge applies key_value_replace to JSON files only so far, so YAML files in scope are left as they are.",
                               "Check these files by hand.", ", ".join(sorted(yaml_files)[:5])))
        if not hits:
            findings.append(_f("param.unmatched", "warning", f"{rule.find!r} matched nothing.",
                               "Check the find value in parameter.yml.", f"{rule.source} · {rule.label}"))
    if skipped:
        findings.append(_f("param.regex-budget", "error",
                           f"{len(skipped)} regex rule{' wasn' if len(skipped) == 1 else 's weren'}'t applied, because the regex "
                           f"rules before them used up the preview's {REGEX_TOTAL_SECONDS:.0f} seconds.",
                           "Simplify the slow patterns, or narrow them with item_type, item_name or file_path.",
                           ", ".join(skipped[:10]) + (" and more" if len(skipped) > 10 else "")))
    return {"items": out, "replacements": replacements, "findings": findings}


class RegexFailed(Exception):
    """The worker couldn't apply a regex rule (the pattern no longer compiles, for example)."""


class RegexTimeout(Exception):
    """A regex rule ran past REGEX_SECONDS and its process was stopped."""


def _run_regex(pattern: str, ignore_case: bool, value: str, texts: dict[tuple[int, str], str],
               seconds: float = REGEX_SECONDS) -> dict[tuple[int, str], tuple[str, int]]:
    """Replace group 1 of ``pattern`` in each text, in a separate process (deploy_regex) that is killed
    after ``seconds``: re can't be stopped from inside, and the pattern comes from the repository."""
    if not texts:
        return {}
    keys = list(texts)
    job = json.dumps({"pattern": pattern, "ignore_case": ignore_case, "value": value,
                      "files": [[str(n), texts[k]] for n, k in enumerate(keys)]}, ensure_ascii=False).encode("utf-8")
    try:
        done = subprocess.run([sys.executable, "-m", "fabric_desktop.deploy_regex"], input=job,  # noqa: S603 - our own module, no shell
                              capture_output=True, timeout=max(seconds, 0.1), check=False,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise RegexTimeout() from None
    if done.returncode != 0:
        last = done.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or ["the worker stopped"]
        raise RegexFailed(last[0][:300])
    return {keys[int(k)]: (new, int(n)) for k, new, n in json.loads(done.stdout.decode("utf-8"))["results"]}


def prepare(repo: str | Path, folder: str, environment: str, target: Target) -> dict[str, Any]:
    """Read the source folder and apply its parameters for ``environment``: the items as they'd deploy to
    ``target``, every replacement made, and every finding. Reads files only."""
    if not environment or len(environment) > 100:
        raise SourceError("Pick the environment to deploy to.")
    root = source_root(repo, folder)
    read = read_source(root)
    params = load_parameters(root, environment)
    applied = apply_parameters(read["items"], params["rules"], target)
    order = {"error": 0, "warning": 1, "info": 2}
    findings = sorted(read["findings"] + params["findings"] + applied["findings"], key=lambda f: order[f["level"]])
    return {"root": str(root), "environment": environment, "parameter_file": params["file"],
            "items": applied["items"], "replacements": applied["replacements"], "findings": findings}
