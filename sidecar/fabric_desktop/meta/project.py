"""The metadata project: a folder of config and code that defines every managed table.

    layers.toml                  ordered layers and each layer's policy
    environments.toml            where Dev, Test and Prod write, and each one's Keys workspace
    exceptions.toml              approved rule exceptions (reason, approver, expiry)
    metadata/entities/*.toml     one file per managed table
    metadata/keys/*.toml         one key table per business key, plus source_systems.toml
    transforms/*.py              custom Python: hooks, custom checks, custom steps
    tests/*.py                   tests that custom code points at

Each layer is its own lakehouse (``LH_<Layer>``) in every environment. An entity is
named ``<layer>.<table>`` or ``<layer>.<schema>.<table>``.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import importlib
import inspect
import json
import os
import re
import sys
import tomllib
from dataclasses import dataclass, field
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

import polars as pl

from .. import delta_profile
from ..filenames import WINDOWS_DEVICES  # Windows device names (NUL, CON, COM1 and the rest)
from . import freshness as freshness_mod
from . import objectives as objectives_mod
from . import keys as keys_mod
from . import mesh as mesh_mod
from ..jsonfile import write_text
from ..redact import one_line

MAX_LAYERS = 10
# Fabric's table maintenance won't VACUUM with less than 7 days' retention.
DEFAULT_RETENTION_DAYS = 7
MAX_RETENTION_DAYS = 3650
SYSTEM_COLUMNS = ["_run_id", "_loaded_at"]
SCD2_COLUMNS = ["valid_from", "valid_to", "is_current", "row_hash"]
DRIFT_POLICIES = ("evolve", "ignore_new", "strict")
DEDUPE_KEEPS = ("newest", "oldest")  # [[clean]] dedupe_keep = "<which>:<column>"
REQUIRED_CHECKS = ("key_not_null", "key_unique")
LOAD_MODES = ("full", "incremental", "scd1", "scd2")
# [load] deletes: what an incremental run does with a key the source no longer has. "none" (the
# default) leaves the row as it is; "soft" marks it with DELETE_COLUMNS; "hard" removes it.
DELETE_MODES = ("none", "soft", "hard")
DELETE_COLUMNS = ["is_deleted", "deleted_at"]
# [load] max_deletes: the most live keys one run may mark or remove, as "N%" of them or a count. A
# source that is cut short or whose key type drifted looks like a mass delete; the run stops instead.
DEFAULT_MAX_DELETES = "20%"
_MAX_DELETES = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*%\s*$")
_LOOKBACK = re.compile(r"^\s*(\d+)\s*(minute|minutes|min|mins|hour|hours|day|days)\s*$", re.IGNORECASE)
LOGIC_KEYS = ("source", "load", "contract", "clean", "derive", "check", "hooks", "step", "scd", "lookup", "keys")
# Settings that change how a run reads its source, never the rows it writes: changing one isn't a
# logic change, so it doesn't ask whether to rebuild. (A lookback reads rows again; the MERGE on the
# key makes them land once, so the table is the same.)
OPERATIONAL_KEYS = (("source", "new_files_only"), ("load", "memory_guard"), ("load", "batch_by"),
                    ("load", "lookback"), ("load", "max_deletes"))
CUSTOM_RULES = ("owner", "custom_code_owner", "custom_code_test", "key_not_null", "key_unique",
                "surrogate_keys")
ENVIRONMENTS = ("dev", "test", "prod")
# An approved exception that ends inside this window raises a notice before the save gate fails.
EXCEPTION_WARN_DAYS = 14
_LAYER_NAME = re.compile(r"^[a-z][a-z0-9_]{0,30}$")
# An entity's name is its file's name and, part by part, its table's folders: none may be empty or
# hold a path separator, a drive colon, or another character Windows refuses in a file name.
_PATH_CHARS = re.compile(r'[/\\:*?"<>|\x00-\x1f]')
# Each part is also a folder of the table on this PC (<lakehouse>/Tables/<schema>/<table>), so not a name
# Windows keeps for a device, and the whole name with .toml fits in a file name.
# Windows device names. Windows drops spaces and dots at the end of a folder name, so "con " is CON too.
_DEVICE_NAMES = WINDOWS_DEVICES
MAX_ENTITY_NAME = 200
_IGNORED = {".git", ".local", "__pycache__", ".pytest_cache"}
# Where each environment writes and runs is deployment settings, not logic: changing it
# mustn't make an environment look out of date and ask for another promote.
_UNVERSIONED = {"environments.toml"}


class GateError(Exception):
    """A gate refused an action. ``errors`` lists every reason."""

    def __init__(self, gate: str, errors: list[str]):
        self.gate, self.errors = gate, errors
        super().__init__(f"Blocked by the {gate} gate:\n" + "\n".join(f"- {e}" for e in errors))


def parse_lookback(value: Any) -> dt.timedelta | int | None:
    """[load] lookback: how far before the saved watermark an incremental run reads again, so rows
    that arrive late still land. "2 hours", "30 minutes" or "3 days" for a date or datetime
    watermark; a whole number for a numeric one. None when unset; ValueError when it can't be read."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(value)
    if isinstance(value, int):
        if value < 0:
            raise ValueError(value)
        return value
    m = _LOOKBACK.fullmatch(value) if isinstance(value, str) else None
    if not m:
        raise ValueError(value)
    n, unit = int(m.group(1)), m.group(2).lower()
    if unit.startswith("min"):
        return dt.timedelta(minutes=n)
    return dt.timedelta(hours=n) if unit.startswith("hour") else dt.timedelta(days=n)


def parse_max_deletes(value: Any) -> tuple[str, float]:
    """[load] max_deletes: ("share", 0..1) for "N%", or ("count", n) for a whole number. ValueError
    when it can't be read."""
    if isinstance(value, bool):
        raise ValueError(value)
    if isinstance(value, int):
        if value < 0:
            raise ValueError(value)
        return "count", float(value)
    m = _MAX_DELETES.fullmatch(value) if isinstance(value, str) else None
    if not m or float(m.group(1)) > 100:
        raise ValueError(value)
    return "share", float(m.group(1)) / 100


# The shape the code that reads an entity file expects of it. It is checked once, where the file is read,
# so a hand edit such as source = "x" or keys = 5 is a load error instead of a crash wherever it is read.
# ([model], [freshness], [objectives], [source] entity, files, landing and rename, a derive's or a check's
# expr and the delta_ keys say what is wrong with them in the save gate, so they aren't checked here.)
_SPEC_TABLES = ("source", "load", "contract", "hooks", "step", "scd")
_SPEC_TABLE_LISTS: dict[str, tuple[str, ...]] = {  # [[section]], and the fields each one needs as a name
    "clean": (), "derive": ("column",), "check": (), "lookup": ("dim", "as"), "keys": ()}
# [load] watermark isn't here: validate names a watermark that isn't one column name (_watermark_problems).
_SPEC_TEXT = {"source": ("link",), "hooks": ("after_clean", "before_write", "test"),
              "step": ("custom", "test"), "scd": ("surrogate_key",)}
_SPEC_TEXT_LISTS = {"contract": ("keys",), "hooks": ("adds",), "catalog": ("tags", "terms")}
_SPEC_ITEM_TEXT = {"clean": ("column",), "derive": (), "check": ("column", "python", "test"),
                   "lookup": ("on", "at"), "keys": ()}


def _part(spec: dict[str, Any], section: str) -> dict[str, Any]:
    value = spec.get(section)
    return value if isinstance(value, dict) else {}


def spec_shape_problem(spec: dict[str, Any]) -> str | None:
    """Why an entity file's sections don't have the shape KratosForge reads them in, or None."""
    if not isinstance(spec.get("name", ""), str):
        return 'name must be text, like name = "silver.orders"'
    for section in _SPEC_TABLES:
        if not isinstance(spec.get(section, {}), dict):
            return f"[{section}] must be a table of settings, with its lines under a [{section}] line"
    for section, fields in _SPEC_TEXT.items():
        for f in fields:
            if not isinstance(_part(spec, section).get(f, ""), str):
                return f"[{section}] {f} must be text"
    for section, fields in _SPEC_TEXT_LISTS.items():
        for f in fields:
            value = _part(spec, section).get(f, [])
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                return f'[{section}] {f} must be a list of names, like {f} = ["id"]'
    if not isinstance(_part(spec, "catalog").get("columns", {}), dict):
        return "[catalog] columns must be one [catalog.columns.<column>] table for each column"
    columns = _part(spec, "contract").get("columns", {})
    if not isinstance(columns, dict) or not all(isinstance(v, str) for v in columns.values()):
        return '[contract] columns maps each column to its type, like columns = { id = "int" }'
    for section, needed in _SPEC_TABLE_LISTS.items():
        items = spec.get(section, [])
        if section == "keys" and not isinstance(items, list):
            continue  # validate_keys says keys must be [[keys]] blocks
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            return f"[[{section}]] must be a list of tables, each under its own [[{section}]] line"
        for item in items:
            for f in needed:
                if not isinstance(item.get(f), str) or not item[f]:
                    return f"each [[{section}]] needs {f} set to a name"
            for f in _SPEC_ITEM_TEXT[section]:
                if not isinstance(item.get(f, ""), str):
                    return f"[[{section}]] {f} must be text"
            if section == "check" and "exists_in" in item and (
                    not isinstance(item["exists_in"], str) or "." not in item["exists_in"]):
                return '[[check]] exists_in names an entity and column, like exists_in = "silver.customers.id"'
            bk = item.get("business_key", []) if section == "keys" else []
            if not all(isinstance(c, str) for c in as_list(bk)):
                return '[[keys]] business_key names the source columns, like business_key = ["customer_id"]'
    return None


def as_list(v: Any) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


@dataclass
class Layer:
    name: str
    drift: str = "ignore_new"
    required_checks: list[str] = field(default_factory=list)
    reads_from: list[str] = field(default_factory=list)  # empty: any earlier layer
    description: str = ""
    require_keys: bool = False  # every table in the layer must take surrogate keys from LH_Keys
    retention_days: int = DEFAULT_RETENTION_DAYS  # how far back its tables can be restored (VACUUM keeps this long)
    workspace: str = ""  # workspace designation (ingest, product, ...); empty: the environment's workspace

    @property
    def lakehouse(self) -> str:
        return "LH_" + self.name[:1].upper() + self.name[1:]

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "drift": self.drift, "required_checks": self.required_checks,
                "reads_from": self.reads_from, "description": self.description, "lakehouse": self.lakehouse,
                "require_keys": self.require_keys, "retention_days": self.retention_days,
                "workspace": self.workspace}


@dataclass
class Entity:
    name: str
    spec: dict
    path: Path

    @property
    def layer(self) -> str:
        return self.name.split(".")[0]

    @property
    def schema(self) -> str:
        parts = self.name.split(".")
        return parts[1] if len(parts) == 3 else "dbo"

    @property
    def table(self) -> str:
        return self.name.split(".")[-1]

    @property
    def mode(self) -> str:
        return self.spec.get("load", {}).get("mode", "full")

    @property
    def keys(self) -> list[str]:
        return list(self.spec.get("contract", {}).get("keys", []))

    @property
    def columns(self) -> dict[str, str]:
        cols = dict(self.spec.get("contract", {}).get("columns", {}))
        for k in keys_mod.entity_keys(self):
            cols.setdefault(k["column"], "int32")
        return cols

    @property
    def key_columns(self) -> list[str]:
        return [k["column"] for k in keys_mod.entity_keys(self)]

    @property
    def derived(self) -> list[str]:
        return [d["column"] for d in self.spec.get("derive", [])]

    @property
    def hook_adds(self) -> list[str]:
        return list(self.spec.get("hooks", {}).get("adds", []))

    @property
    def deletes(self) -> str:
        """[load] deletes on an incremental load: none (the default), soft or hard."""
        return str(self.spec.get("load", {}).get("deletes", "none"))

    @property
    def max_deletes(self) -> tuple[str, float]:
        """[load] max_deletes, read; the default when unset or unreadable (the save gate says which)."""
        try:
            return parse_max_deletes(self.spec.get("load", {}).get("max_deletes", DEFAULT_MAX_DELETES))
        except ValueError:
            return parse_max_deletes(DEFAULT_MAX_DELETES)

    @property
    def soft_deletes(self) -> bool:
        return self.mode == "incremental" and self.deletes == "soft"

    @property
    def surrogate_key(self) -> str | None:
        return self.spec.get("scd", {}).get("surrogate_key")

    @property
    def delta_features(self) -> str | None:
        """delta_features: which Delta table features a write may leave on, None for the default (Preview)."""
        value = self.spec.get("delta_features")
        return value if isinstance(value, str) else None

    def delta_summary(self) -> dict[str, Any]:
        """The table's Delta feature choice, its readers, and why each choice would break one of them."""
        readers = list(delta_profile.table_readers(self.spec)) if not delta_profile.choice_problems(self.spec) \
            else list(delta_profile.DEFAULT_READERS)
        return {"features": self.delta_features, "readers": readers,
                "reader_names": [delta_profile.READERS[r] for r in readers],
                "accepted": list(self.spec.get("delta_accepted") or []),
                "default": delta_profile.DEFAULT_PROFILE.name,
                "reasons": {c or "default": delta_profile.choice_reasons(c, readers)
                            for c in (None, *delta_profile.TABLE_CHOICES)},
                "problems": delta_profile.choice_problems(self.spec)}

    @property
    def date_column(self) -> str | None:
        """The date column that makes this dimension the semantic model's date table ([model] date_column)."""
        model = self.spec.get("model")
        return (model.get("date_column") or None) if isinstance(model, dict) else None

    def logic_hash(self) -> str:
        logic = {k: self.spec.get(k) for k in LOGIC_KEYS}
        for section, key in OPERATIONAL_KEYS:  # how a run reads, not what it produces
            part = logic.get(section)
            if isinstance(part, dict) and key in part:
                logic[section] = {k: v for k, v in part.items() if k != key}
        return hashlib.sha1(json.dumps(logic, sort_keys=True, default=str).encode(), usedforsecurity=False).hexdigest()[:8]

    def sources(self) -> list[str]:
        # Names only: an odd value saved by hand (a nested list, a table) is a save-gate error, not a crash.
        return [s for s in as_list(self.spec.get("source", {}).get("entity")) if isinstance(s, str)]

    def code_reads(self) -> list[str]:
        """The entities ``[hooks] reads`` and ``[step] reads`` let custom code read. Names only: an odd value
        saved by hand (a nested list, a table, a number) is a save-gate error, not a crash, and a bare string
        is read as one name rather than split into its characters."""
        out: list[str] = []
        for section in ("hooks", "step"):
            part = self.spec.get(section, {})
            reads = part.get("reads") if isinstance(part, dict) else None
            out += [r for r in as_list(reads) if isinstance(r, str) and r]
        return out

    def reads(self) -> list[str]:
        """Every entity this one reads, from any part of its config."""
        out = list(self.sources())
        out += self.code_reads()
        for chk in self.spec.get("check", []):
            if "exists_in" in chk:
                out.append(chk["exists_in"].rsplit(".", 1)[0])
        for lk in self.spec.get("lookup", []):
            out.append(lk["dim"])
        return list(dict.fromkeys(out))

    def mode_columns(self) -> set[str]:
        cols = set()
        if self.mode in ("scd1", "scd2") and self.surrogate_key:
            cols.add(self.surrogate_key)
        if self.mode == "scd2":
            cols |= set(SCD2_COLUMNS)
        for lk in self.spec.get("lookup", []):
            cols.add(lk["as"])
        if self.soft_deletes:
            cols |= set(DELETE_COLUMNS)
        return cols | set(self.key_columns)

    def made_on_write(self) -> set[str]:
        """The columns a run adds as it writes the table, after its checks: a dimension's surrogate key, a Type 2
        dimension's history columns and soft-delete marks. (It stamps _run_id and _loaded_at then too; no
        contract lists those, so the gate already calls them unknown.) Listing one of these in the contract
        doesn't put it on the rows before the write, unless they already had it."""
        cols = set()
        if self.mode in ("scd1", "scd2") and self.surrogate_key:
            cols.add(self.surrogate_key)
        if self.mode == "scd2":
            cols |= set(SCD2_COLUMNS)
        if self.soft_deletes:
            cols |= set(DELETE_COLUMNS)
        return cols

    def table_columns(self) -> set[str]:
        """The columns the table has, its system columns aside: the contract's, as _contract_out keeps them
        (a derived, hook or lookup column it doesn't list is dropped), and what the write adds."""
        return set(self.columns) | self.made_on_write()

    def checked_columns(self, before: set[str]) -> set[str]:
        """The columns a run's rows have when its checks run, and when a dimension is merged after them:
        _contract_out keeps the contract's columns and drops the rest. A contract column the write makes is
        there only if the rows had it already (``before``: what the source gives and the steps make)."""
        made = self.made_on_write()
        return {c for c in self.columns if c not in made or c in before}

    def python_refs(self) -> Iterator[tuple[str, str, dict[str, Any]]]:
        """(kind, "module:function", settings) for every piece of custom code."""
        hooks = self.spec.get("hooks", {})
        for point in ("after_clean", "before_write"):
            if point in hooks:
                yield f"hook {point}", hooks[point], hooks
        for c in self.spec.get("check", []):
            if "python" in c:
                yield "custom check", c["python"], c
        if "custom" in self.spec.get("step", {}):
            yield "custom step", self.spec["step"]["custom"], self.spec["step"]

    def summary(self) -> dict[str, Any]:
        s = self.spec
        src = s.get("source", {})
        return {
            "name": self.name, "layer": self.layer, "schema": self.schema, "table": self.table,
            "owner": s.get("owner", ""), "mode": self.mode, "watermark": s.get("load", {}).get("watermark"),
            "source": src.get("files") or (f"landing {src['landing']}" if src.get("landing") else "")
            or src.get("from") or src.get("table")
            or (f"link {src['link']}" if src.get("link") else "")
            or ", ".join(self.sources()) or ("custom step" if s.get("step") else ""),
            "clean": len(s.get("clean", [])), "derive": len(s.get("derive", [])), "checks": len(s.get("check", [])),
            "custom": [kind for kind, _, _ in self.python_refs()],
            "keys": self.keys, "columns": self.columns, "surrogate_keys": keys_mod.entity_keys(self), "derived": self.derived, "hook_adds": self.hook_adds,
            "reads": self.reads(), "path": str(self.path), "freshness": freshness_mod.promise(s),
            "objective": objectives_mod.objective(s), "criticality": (s.get("objectives") or {}).get("criticality")
            if isinstance(s.get("objectives"), dict) else None,
            "link": src.get("link"), "description": mesh_mod.entity_catalog(self)["description"],
            "delta": self.delta_summary(),
        }


def write_layers_file(root: Path, layers: list[Layer], rules: dict[str, Any]) -> None:
    lines = ["# Layers, in order. Each one is its own lakehouse (LH_<Layer>) in every environment.", ""]
    if rules:
        lines.append("[rules]")
        lines += [f"{k} = {json.dumps(v)}" for k, v in rules.items()]
        lines.append("")
    for l in layers:
        lines += ["[[layer]]", f"name = {json.dumps(l.name)}", f"drift = {json.dumps(l.drift)}",
                  f"required_checks = {json.dumps(l.required_checks)}"]
        if l.reads_from:
            lines.append(f"reads_from = {json.dumps(l.reads_from)}")
        if l.description:
            lines.append(f"description = {json.dumps(l.description)}")
        if l.require_keys:
            lines.append("require_keys = true")
        if l.retention_days != DEFAULT_RETENTION_DAYS:
            lines.append(f"retention_days = {int(l.retention_days)}")
        if l.workspace:
            lines.append(f"workspace = {json.dumps(l.workspace)}")
        lines.append("")
    write_text(Path(root) / "layers.toml", "\n".join(lines))


# What tomllib can't read although it is TOML: it raises a plain ValueError for a number of more than
# 4,300 digits and RecursionError for lists or tables nested a few hundred deep.
TOML_LIMIT = "it holds a number too long or lists or tables nested too deep to read"


def _project_toml(path: Path) -> dict[str, Any]:
    """A project-wide TOML file. TOMLDecodeError (a ValueError) when it isn't TOML, and a ValueError
    naming it when it is past what tomllib can read (TOML_LIMIT)."""
    text = path.read_text(encoding="utf-8")
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raise
    except (ValueError, RecursionError):
        raise ValueError(f"The project can't be opened, because {path.name} {TOML_LIMIT.removeprefix('it ')}. "
                         "Fix the file, then open the project again.") from None


_LAYER_FIELDS: dict[str, type] = {"name": str, "drift": str, "required_checks": list, "reads_from": list, "description": str,
                 "require_keys": bool, "retention_days": int, "workspace": str}


def _read_layers(cfg: dict[str, Any]) -> list[Layer]:
    """The [[layer]] tables of layers.toml, or ValueError naming the first one that a hand edit broke."""
    def refused(why: str) -> ValueError:
        return ValueError(f"The project can't be opened, because in layers.toml {why}. "
                          "Fix the file, then open the project again.")
    if not isinstance(cfg.get("rules", {}), dict):
        raise refused("[rules] must be a table of settings")
    layers = cfg.get("layer", [])
    if not isinstance(layers, list) or not all(isinstance(l, dict) for l in layers):
        raise refused("each layer must be under its own [[layer]] line")
    out = []
    for n, l in enumerate(layers, 1):
        if not isinstance(l.get("name"), str) or not l["name"]:
            raise refused(f"layer {n} needs a name")
        for k, v in l.items():
            kind = _LAYER_FIELDS.get(k)
            if k == "lakehouse":
                continue
            if kind is None:
                raise refused(f"layer {l['name']} has a setting KratosForge doesn't know ({one_line(k, 40)})")
            if not isinstance(v, kind) or (kind is int and isinstance(v, bool)) or (
                    isinstance(v, list) and not all(isinstance(x, str) for x in v)):
                raise refused(f"layer {l['name']} {k} must be " + {
                    str: "text", list: "a list of names", bool: "true or false", int: "a whole number"}[kind])
        out.append(Layer(**{k: v for k, v in l.items() if k != "lakehouse"}))
    return out


class Project:
    def __init__(self, root: Path | str, local_data: Path | None = None):
        self.root = Path(root)
        self._local_data = local_data  # a released copy keeps its environments' local tables with the project's
        self.reload()

    @property
    def entities_dir(self) -> Path:
        return self.root / "metadata" / "entities"

    @property
    def local_data(self) -> Path:
        return self._local_data or self.root / ".local"

    def reload(self) -> None:
        cfg = _project_toml(self.root / "layers.toml")
        self.layers = _read_layers(cfg)
        self.rules = cfg.get("rules", {})
        self.entities: dict[str, Entity] = {}
        self.load_errors: list[str] = []
        for p in sorted(self.entities_dir.glob("*.toml")):
            try:
                spec = tomllib.loads(p.read_text(encoding="utf-8"))
            except tomllib.TOMLDecodeError as exc:
                self.load_errors.append(f"{p.name}: not valid TOML ({exc})")
                continue
            except UnicodeDecodeError:
                self.load_errors.append(f"{p.name}: not UTF-8 text")
                continue
            except (ValueError, RecursionError):  # tomllib's own limits: a 5,000-digit number, deep nesting
                self.load_errors.append(f"{p.name} wasn't loaded, because {TOML_LIMIT}. Fix the file, then reload.")
                continue
            except OSError as exc:  # a folder named like an entity file, one that can't be opened
                self.load_errors.append(f"{p.name}: can't be read ({exc.strerror or type(exc).__name__})")
                continue
            if problem := spec_shape_problem(spec):
                self.load_errors.append(f"{p.name} wasn't loaded, because {problem}. Fix the file, then reload.")
                continue
            name = spec.get("name") or p.stem
            if p.stem != name:
                self.load_errors.append(f"{p.name}: file name must match its name ({one_line(name, 80)})")
            self.entities[name] = Entity(name, spec, p)
        exc_file = self.root / "exceptions.toml"
        self.exceptions = _project_toml(exc_file).get("exception", []) \
            if exc_file.exists() else []
        if not isinstance(self.exceptions, list) or not all(isinstance(x, dict) for x in self.exceptions):
            raise ValueError("The project can't be opened, because exceptions.toml must list each exception "
                             "under its own [[exception]] line. Fix the file, then open the project again.")
        env_file = self.root / "environments.toml"
        self.environments = _project_toml(env_file) if env_file.exists() else {}
        for env in ENVIRONMENTS:  # edited by hand (dev = "x"): said here, not an AttributeError wherever it is read
            if not isinstance(self.environments.get(env, {}), dict):
                raise ValueError(f"environments.toml: [{env}] isn't a table of settings")
        self.key_tables, self.key_errors = keys_mod.load_key_tables(self.root)
        self.source_systems, more = keys_mod.load_source_systems(self.root)
        self.key_errors += more
        for env in ENVIRONMENTS:
            self.environments.setdefault(env, {"target": "local"} if env == "dev" else {"workspace_id": ""})
        self.info, self.products, self.links, self.mesh_errors = mesh_mod.load(self.root)
        self.purge_code()

    def purge_code(self) -> None:
        """Forget imported custom code so edits to transforms/ take effect on the next run."""
        root = str(self.root)
        if root not in sys.path:
            sys.path.insert(0, root)
        for mod in [m for m in sys.modules if m == "transforms" or m.startswith("transforms.")]:
            del sys.modules[mod]
        importlib.invalidate_caches()

    @property
    def version(self) -> str:
        """Content hash of every config and code file, so any edit makes a new version."""
        h = hashlib.sha1(usedforsecurity=False)
        for p in sorted(self.versioned_files()):
            rel = p.relative_to(self.root)
            if p.is_file() and not (set(rel.parts) & _IGNORED) and p.suffix not in (".pyc",) \
                    and rel.as_posix() not in _UNVERSIONED:
                h.update(rel.as_posix().encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n"))
        return h.hexdigest()[:7]

    def versioned_files(self) -> list[Path]:
        """Every file under the project folder outside the ignored folders, which are never entered:
        .local holds the environment's tables on this PC, whose files grow with every run, and walking
        them made each run slower than the last."""
        found = []
        for folder, dirs, files in os.walk(self.root):
            dirs[:] = [d for d in dirs if d not in _IGNORED]
            found += [Path(folder, f) for f in files]
        return found

    def fingerprint(self, e: Entity) -> str:
        """The entity's logic plus any Python it runs, so code changes count as logic changes."""
        h = hashlib.sha1(e.logic_hash().encode(), usedforsecurity=False)
        if any(True for _ in e.python_refs()):
            for p in sorted((self.root / "transforms").rglob("*.py")):
                h.update(p.relative_to(self.root).as_posix().encode() + p.read_bytes().replace(b"\r\n", b"\n"))
        return h.hexdigest()[:8]

    def layer_names(self) -> list[str]:
        return [l.name for l in self.layers]

    def layer_index(self, name: str) -> int:
        return self.layer_names().index(name)

    def layer(self, name: str) -> Layer:
        return self.layers[self.layer_index(name)]

    def delta_policies(self) -> dict[tuple[str, str, str], tuple[delta_profile.Profile, tuple[str, ...]]]:
        """Each entity table's Delta profile and readers, by (lakehouse, schema, table), for Store.delta_policies."""
        names = set(self.layer_names())
        return {(self.layer(e.layer).lakehouse, e.schema, e.table): delta_profile.table_policy(e.spec)
                for e in self.entities.values() if e.layer in names}

    # ---- layer management

    def write_layers(self, layers: list[Layer]) -> None:
        write_layers_file(self.root, layers, self.rules)

    def set_layers(self, layers: list[Layer]) -> None:
        """Replace the layer list, keeping the old one if the result breaks any entity."""
        problems = []
        names = [l.name for l in layers]
        if not layers:
            problems.append("a project needs at least one layer")
        if len(layers) > MAX_LAYERS:
            problems.append(f"a project can have at most {MAX_LAYERS} layers")
        if len(set(names)) != len(names):
            problems.append("layer names must be unique")
        for l in layers:
            if not _LAYER_NAME.fullmatch(l.name):
                problems.append(f"layer name {l.name!r} must be lowercase letters, digits or _ and start with a letter")
            if l.drift not in DRIFT_POLICIES:
                problems.append(f"layer {l.name}: drift must be one of {', '.join(DRIFT_POLICIES)}")
            if not isinstance(l.retention_days, int) or not DEFAULT_RETENTION_DAYS <= l.retention_days <= MAX_RETENTION_DAYS:
                problems.append(f"layer {l.name}: keep versions for {DEFAULT_RETENTION_DAYS} to {MAX_RETENTION_DAYS} days "
                                f"(Fabric needs at least {DEFAULT_RETENTION_DAYS})")
        for e in self.entities.values():
            if e.layer not in names:
                problems.append(f"layer {e.layer} still has entities: {e.name}")
        if problems:
            raise GateError("save", sorted(set(problems)))
        old = (self.root / "layers.toml").read_text(encoding="utf-8")
        self.write_layers(layers)
        self.reload()
        errors = [e for e in validate(self) if "layer" in e or "reads" in e]
        if errors:
            write_text(self.root / "layers.toml", old)
            self.reload()
            raise GateError("save", errors)

    def active_exception(self, entity: str, rule: str, today: dt.date) -> dict | None:
        for e in self.exceptions:
            if e.get("entity") == entity and e.get("rule") == rule:
                exp = str(e.get("expires", "permanent"))
                if exp == "permanent":
                    return e
                try:  # an expiry that isn't a date is in force for no one; the save gate says so
                    if dt.date.fromisoformat(exp) >= today:
                        return e
                except ValueError:
                    continue
        return None

    def summary(self, today: dt.date | None = None) -> dict[str, Any]:
        today = today or dt.date.today()
        errors = validate(self, today)
        return {
            "path": str(self.root), "version": self.version,
            "layers": [l.to_dict() | {"entities": sum(e.layer == l.name for e in self.entities.values())}
                       for l in self.layers],
            "entities": [e.summary() for e in sorted(self.entities.values(),
                                                     key=lambda e: (self._layer_pos(e), e.name))],
            "environments": self.environments,
            "exceptions": self.exceptions,
            "exception_notices": describe_exceptions(self, today),
            "key_tables": [kt.summary() | {"used_by": [e.name for e in self.entities.values()
                                                        if kt.name in [k["table"] for k in keys_mod.entity_keys(e)]]}
                           for kt in sorted(self.key_tables.values(), key=lambda k: k.name)],
            "source_systems": [s.to_dict() for s in sorted(self.source_systems, key=lambda s: s.id)],
            "errors": errors,
            "run_order": run_order(self) if not any("cycle" in e for e in errors) else [],
            "project": mesh_mod.identity(self),
            "products": [p.summary() for p in sorted(self.products.values(), key=lambda p: p.name)],
            "links": [l.summary() for l in sorted(self.links.values(), key=lambda l: l.alias)],
            "designations": [{"id": d, "label": mesh_mod.DESIGNATION_LABELS[d]} for d in mesh_mod.DESIGNATIONS],
        }

    def _layer_pos(self, e: Entity) -> int:
        return self.layer_index(e.layer) if e.layer in self.layer_names() else 99


def describe_exceptions(project: Project, today: dt.date | None = None,
                        warn_days: int = EXCEPTION_WARN_DAYS) -> list[dict[str, Any]]:
    """Each approved exception, and whether it is in force, about to end, or already ended.

    ``owner`` is the table's owner. ``notice`` is set when someone should see it: the exception
    ends within ``warn_days`` (including today), has already ended, or its expiry is not a date.
    """
    today = today or dt.date.today()
    rows: list[dict[str, Any]] = []
    for raw in project.exceptions:
        entity = str(raw.get("entity") or "")
        rule = str(raw.get("rule") or "")
        expires = str(raw.get("expires", "permanent"))
        ent = project.entities.get(entity)
        owner = str(ent.spec.get("owner", "")) if ent else ""
        who = entity or "An exception"
        days_left: int | None = None
        notice = ""
        if expires == "permanent":
            status = "permanent"
        else:
            try:
                exp = dt.date.fromisoformat(expires)
            except ValueError:
                status = "invalid"
                notice = f"{who}: the exception for {rule} has an expiry that isn't a date ({expires})"
            else:
                days_left = (exp - today).days
                if days_left < 0:
                    status = "expired"
                    notice = (f"{who}: the exception for {rule} expired on {expires}. "
                              "The save gate fails again until the rule is met or the exception is renewed.")
                elif days_left <= warn_days:
                    status = "expiring"
                    when = "today" if days_left == 0 else f"in {days_left} day" + ("" if days_left == 1 else "s")
                    notice = f"{who}: the exception for {rule} expires {when} ({expires})"
                else:
                    status = "active"
        rows.append({
            "entity": entity, "rule": rule, "reason": str(raw.get("reason") or ""),
            "approver": str(raw.get("approver") or ""), "expires": expires, "owner": owner,
            "status": status, "days_left": days_left, "notice": notice,
        })
    return rows


# --------------------------------------------------------------------------- gate 1: on save


# Polars parses a chain of operators (a + b + c ...) recursively, and a long enough one overflows the
# stack and kills the process instead of raising: about 2,000 links on an 8 MB stack, 250 on a 1 MB
# thread stack. An expression with more operators than this is refused before Polars sees it.
MAX_EXPR_OPERATORS = 200
# Polars' parser takes exponential time on deep nesting (CAST(CAST(... 50 deep runs for minutes), with no operator.
MAX_EXPR_DEPTH = 32
_QUOTED_PART = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|`(?:[^`]|``)*`")
_OPERATOR = re.compile(r"[-+*/%<>=|&^~!]+|\b(?:AND|OR|NOT|IS|IN|LIKE|ILIKE|BETWEEN)\b", re.IGNORECASE)


def sql_expr(expr: str) -> pl.Expr:
    """``pl.sql_expr``, but raising ValueError for an expression too long to parse without crashing."""
    if not isinstance(expr, str):
        raise TypeError("an expression must be text")
    bare = _QUOTED_PART.sub("''", expr)
    if len(_OPERATOR.findall(bare)) > MAX_EXPR_OPERATORS:
        raise ValueError(f"expression has more than {MAX_EXPR_OPERATORS} operators, so split it into steps")
    depth = deepest = 0
    for ch in bare:
        if ch == "(":
            depth += 1
            deepest = max(deepest, depth)
        elif ch == ")":  # an unmatched ) never hides the nesting after it
            depth = max(0, depth - 1)
    if deepest > MAX_EXPR_DEPTH:
        raise ValueError(f"expression nests more than {MAX_EXPR_DEPTH} brackets deep, so split it into steps")
    return pl.sql_expr(expr)


def check_expr(expr: str, available: set[str]) -> list[str]:
    try:
        roots = sql_expr(expr).meta.root_names()
    except Exception as ex:  # noqa: BLE001 - any parse failure is reported as a problem with the expression
        return [f"expression {expr!r} does not parse ({type(ex).__name__})"]
    return [f"uses unknown column {c}" for c in roots if c not in available]


# Polars refuses an expression whose column types don't go together (a number compared with text, text in
# arithmetic) with one of these, on an empty frame as on rows: the run fails the same way.
_TYPE_ERRORS = (pl.exceptions.ComputeError, pl.exceptions.InvalidOperationError, pl.exceptions.SchemaError)


def _kind(dtype: pl.DataType) -> str:
    """A type in the words the save gate's messages use."""
    if dtype == pl.Boolean:
        return "true or false"
    if dtype.is_numeric():
        return "a number"
    if dtype == pl.String:
        return "text"
    if dtype == pl.Date:
        return "a date"
    if isinstance(dtype, pl.Datetime):
        return "a date and time"
    if dtype == pl.Time:
        return "a time of day"
    if isinstance(dtype, pl.Duration):
        return "a length of time"
    if dtype == pl.Null:
        return "only nulls"
    if isinstance(dtype, (pl.List, pl.Array)):
        return "a list"
    return "a value of another kind"


def _compared(subject: str, dtype: pl.DataType) -> str:
    """An example comparison of ``subject`` that gives true or false."""
    if dtype.is_numeric():
        return f"{subject} > 0"
    if dtype == pl.String:
        return f"{subject} = 'some value'"
    if dtype == pl.Date:
        return f"{subject} > date '2026-01-01'"
    if dtype == pl.Boolean:
        return f"{subject} = true"
    return f"{subject} is not null"


def _known_types(columns: dict[str, str]) -> dict[str, pl.DataType]:
    """Contract columns as the Polars types a run casts them to; a type that isn't known is left out
    (and refused on its own)."""
    from .engine import polars_type  # the engine imports this module
    out: dict[str, pl.DataType] = {}
    for c, t in columns.items():
        try:
            out[c] = polars_type(t)
        except (ValueError, AttributeError):
            continue
    return out


def expr_type(expr: str, types: dict[str, pl.DataType]) -> pl.DataType | str | None:
    """What an expression gives on rows of these column types, worked out on an empty frame (quick:
    ``sql_expr`` caps its size, and there are no rows): its type; ``"types"`` when Polars refuses its
    column types, as a run would; ``"pattern"`` for a regular expression that doesn't compile; None when a
    column's type isn't known or the empty frame can't tell, so the gate keeps to what it checked before."""
    try:
        parsed = sql_expr(expr)
        roots = parsed.meta.root_names()
    except Exception:  # noqa: BLE001  # silent-ok: check_expr reports an expression that doesn't parse
        return None
    if any(c not in types for c in roots):
        return None
    try:
        out = pl.DataFrame(schema={c: types[c] for c in dict.fromkeys(roots)}).select(parsed)
    except _TYPE_ERRORS as ex:  # its text is never shown: it can quote the expression's values
        return "pattern" if "regex" in str(ex).lower() else "types"
    except (Exception, pl.exceptions.PanicException):  # noqa: BLE001  # silent-ok: unsure, so the run decides, as before
        return None
    return out.dtypes[0] if out.width == 1 else None


def _mixed_types(expr: str, types: dict[str, pl.DataType]) -> str:
    roots = list(dict.fromkeys(sql_expr(expr).meta.root_names()))
    said = f" ({', '.join(f'{c} is {_kind(types[c])}' for c in roots[:4])})" if roots else ""
    like = f", like {_compared(roots[0], types[roots[0]])}" if roots else ""
    return f"compares or combines values of different types{said}. Compare a column with a value of its own type{like}"


def check_expr_type(expr: str, types: dict[str, pl.DataType]) -> str | None:
    """Why a ``[[check]]`` expression that parses can't run as a check, or None. A run keeps the rows
    whose check is true and fills nulls with false, so true or false, or only nulls, is a check."""
    got = expr_type(expr, types)
    if got is None or got in (pl.Boolean, pl.Null):
        return None
    if got == "types":
        return _mixed_types(expr, types)
    if got == "pattern":
        return "has a pattern that isn't a valid regular expression. Fix the pattern"
    assert isinstance(got, pl.DataType)
    roots = sql_expr(expr).meta.root_names()
    text = expr.strip()
    like = _compared(text, got) if len(text) <= 40 or not roots else _compared(roots[0], types[roots[0]])
    return f"gives {_kind(got)}, not true or false. Compare it, like {like}"


def _stores_as(got: pl.DataType, target: pl.DataType) -> bool:
    """Whether the output contract's cast takes values of type ``got`` to ``target``. That cast keeps
    going on a value it can't read (the row goes to quarantine), but raises on a pair of types it doesn't
    cast at all, and only once there is a row, so it is tried on one value."""
    from .engine import _cast  # the engine imports this module
    try:
        one = pl.Series("v", [0]).cast(got, strict=False).to_frame()
        if one["v"].null_count():
            return True  # no value of this type to try: let the run decide, as before
        one.select(_cast(one, "v", target))
    except _TYPE_ERRORS:
        return False
    except (Exception, pl.exceptions.PanicException):  # noqa: BLE001  # silent-ok: unsure, so the run decides
        return True
    return True


def _derive_types(project: Project, e: Entity) -> dict[str, pl.DataType]:
    """The columns' types where ``[[derive]]`` runs, as far as they are known before a run: an entity
    source's table has its contract's types (by the names [source] rename gives). A file, table or link
    source's types are only known once read, a [[clean]] rule other than trim and case can change a
    column's type, and the entity's own surrogate keys come from the key store, so those are left out."""
    src = e.spec.get("source", {})
    ups = e.sources()
    if not isinstance(src.get("entity"), str) or not ups or ups[0] not in project.entities:
        return {}
    rename = src.get("rename")
    mapping = {k: v for k, v in rename.items() if isinstance(v, str)} if isinstance(rename, dict) else {}
    named = [mapping.get(c, c) for c in project.entities[ups[0]].columns]
    types = {mapping.get(c, c): t for c, t in _known_types(project.entities[ups[0]].columns).items()
             if named.count(mapping.get(c, c)) == 1}
    for r in e.spec.get("clean", []):
        if isinstance(r, dict) and set(r) - {"column", "trim", "case"} and isinstance(r.get("column"), str):
            types.pop(r["column"], None)
    for c in set(e.key_columns) | e.mode_columns():
        types.pop(c, None)
    return types


def load_python(ref: str) -> Any:
    module, fn = ref.split(":")
    return getattr(importlib.import_module(module), fn)


def check_python(ref: str) -> str | None:
    if ":" not in ref or not ref.startswith("transforms."):
        return "must be transforms.<module>:<function>"
    try:
        fn = load_python(ref)
    except Exception as ex:  # noqa: BLE001 - any import failure is reported as the problem with the module
        return f"cannot be imported ({type(ex).__name__}: {ex})"
    params = list(inspect.signature(fn).parameters)
    if params[:2] != ["df", "ctx"]:
        return "must take (df, ctx)"
    return None


def renamed(columns: Iterable[str], rename: Any) -> list[str]:
    """The names ``[source] rename`` leaves, as a run applies it to the rows it reads: each column the
    rename names takes its new name, all at once (so two can swap), and a name the rows don't have is
    skipped. Two columns that end up with one name are a clash the run fails on (see rename_problems)."""
    mapping = {k: v for k, v in rename.items() if isinstance(v, str)} if isinstance(rename, dict) else {}
    return [mapping.get(c, c) for c in columns]


def _made(up: Entity) -> set[str]:
    """Every column ``up``'s config makes or lists: its contract's, and its derived, hook and lookup columns."""
    return set(up.columns) | set(up.derived) | set(up.hook_adds) | up.mode_columns()


def read_in_derives(spec: dict[str, Any]) -> set[str]:
    """The columns the entity's own derives and lookups read: a derived or hook column they use isn't lost
    when the contract leaves it out, since it was used before the write."""
    reads: set[str] = set()
    for d in spec.get("derive", []):
        try:
            reads |= set(sql_expr(d.get("expr", "")).meta.root_names())
        except Exception:  # noqa: BLE001  # silent-ok: check_expr reports an expression that doesn't parse
            continue
    for lk in spec.get("lookup", []):
        if isinstance(lk, dict):
            reads |= {c for c in (lk.get("on"), lk.get("at")) if isinstance(c, str)}
    return reads


def _unwritten_problems(e: Entity, reads: set[str], rewritten: bool) -> list[str]:
    """A hook or derived column that [contract.columns] leaves out is dropped before the write (_contract_out
    keeps the contract's columns). Unless a later step reads it, that loses data without a word, so it is
    refused by name. With a custom step, or hooks at both points, a column may be read where the gate can't
    see, so only a before_write hook's columns are sure to be lost then and nothing is said."""
    kept = set(e.columns) | e.mode_columns()
    spec = e.spec
    hooks = spec.get("hooks", {}) if isinstance(spec.get("hooks"), dict) else {}
    opaque_hooks = bool(spec.get("step")) or {"after_clean", "before_write"} <= set(hooks)
    errors = []
    for c in dict.fromkeys(e.hook_adds):
        if isinstance(c, str) and c not in kept and c not in reads and not opaque_hooks:
            errors.append(f"{e.name}: [hooks] adds {c}, but [contract.columns] doesn't list it, so the run drops "
                          f"it before writing {e.name}. Add {c} to [contract.columns], or take it out of adds")
    for c in dict.fromkeys(e.derived):
        if isinstance(c, str) and c not in kept and c not in reads and not rewritten:
            errors.append(f"{e.name}: [[derive]] {c} isn't in [contract.columns], so the run drops it before "
                          f"writing {e.name}. Add {c} to [contract.columns], or take out the derive")
    return errors


def keeps_new_columns(project: Project, e: Entity) -> bool:
    """Whether a run of ``e`` keeps the source columns its contract doesn't know (drift = "evolve", its own
    or its layer's), as _contract_in decides."""
    policy = e.spec.get("contract", {}).get("drift")
    if policy is None:
        layer = next((l for l in getattr(project, "layers", ()) if l.name == e.layer), None)
        policy = layer.drift if layer else None
    return policy == "evolve"


def entity_output(project: Project, up: Entity) -> list[str]:
    """The columns another entity reads from ``up``'s table (its system columns aside), sorted: its contract's,
    as _contract_out keeps them, and the ones the write adds (Entity.table_columns). A derived, hook or lookup
    column the contract leaves out is dropped, so it isn't there. When ``up`` keeps new columns (drift =
    "evolve"), which ones reach its table depends on what its source has at run time, so every column its
    config makes counts, as before."""
    return sorted(_made(up) if keeps_new_columns(project, up) else up.table_columns())


def entity_makes(up: Entity) -> list[str]:
    """Every column ``up``'s config makes or lists, sorted: what a run of an entity reading ``up`` expects
    before drift review. Wider than entity_output on purpose: a column ``up`` stopped writing can still be
    in its Delta table, and a reader's run leaves such a column alone as it always has."""
    return sorted(_made(up))


def upstream_dropped(project: Project, e: Entity) -> dict[str, tuple[str, str]]:
    """The columns ``e``'s source entity makes but doesn't write (its contract leaves them out, so the run drops
    them), by the name ``e``'s rows would give them: {name: (upstream, upstream's name for it)}."""
    src = e.spec.get("source", {})
    ups = e.sources()
    if not isinstance(src.get("entity"), str) or not ups or ups[0] not in project.entities:
        return {}
    up = project.entities[ups[0]]
    writes = set(entity_output(project, up))
    gone = sorted(_made(up) - writes)
    kept = set(renamed(writes, src.get("rename")))
    return {n: (up.name, c) for c, n in zip(gone, renamed(gone, src.get("rename")), strict=True) if n not in kept}


def _reads_dropped(e: Entity, col: str, dropped: dict[str, tuple[str, str]]) -> str:
    up, orig = dropped[col]
    named = orig if orig == col else f"{orig} (renamed to {col})"
    return (f"{e.name}: reads {named} from {up}, which isn't in {up}'s [contract.columns], so {up} doesn't "
            f"write it. Add {orig} to {up}'s contract or read a column it writes")


def source_columns(project: Project, e: Entity) -> set[str]:
    """The columns the entity's rows have once read: for an entity source, by the names its
    ``[source] rename`` gives them. A file, table or link source's columns aren't known before a run,
    so its contract (or [source] columns) stands for them."""
    src = e.spec.get("source", {})
    if "files" in src or "landing" in src or "table" in src:
        return set(src.get("columns", e.columns))
    if "link" in src:
        link = project.links.get(src["link"])
        return set(src.get("columns") or (link.columns if link else {}) or e.columns)
    cols: set[str] = set()
    for s in e.sources():
        if s in project.entities:
            cols |= set(renamed(entity_output(project, project.entities[s]), src.get("rename"))) | set(SYSTEM_COLUMNS)
    return cols


def rename_problems(project: Project, e: Entity) -> list[str]:
    """``[source] rename`` on an entity source, checked against the columns that entity writes: a name it
    doesn't have renames nothing, and two columns renamed onto one name make the run fail."""
    src = e.spec.get("source", {})
    rename = src.get("rename")
    if not rename or not isinstance(rename, dict) or not all(isinstance(v, str) for v in rename.values()):
        return []  # nothing to check, or the shape is refused on its own
    ups = e.sources()
    if not isinstance(src.get("entity"), str) or not ups or ups[0] not in project.entities:
        return []  # a list, or an entity the project doesn't have: refused on its own
    up = project.entities[ups[0]]
    have = entity_output(project, up)
    # A column up makes but leaves out of its contract renames nothing either, and the run doesn't fail on
    # that: what fails is reading it under its new name, which validate says (see upstream_dropped).
    errors = [f"{e.name}: source rename {k}: {up.name} has no column {k}, so nothing is renamed; use a column "
              f"{up.name} writes, or take {k} out of [source] rename" for k in rename if k not in _made(up)]
    after = renamed(have, rename)
    for name in sorted({c for c in after if after.count(c) > 1}):
        moved = sorted(k for k, v in rename.items() if v == name and k in have and k != name)
        if name in have and name not in rename:
            errors.append(f"{e.name}: source rename gives two columns the name {name} ({', '.join(moved)} and "
                          f"{name} itself), and a table can't hold both; rename {name} too, or pick another new name")
        else:
            errors.append(f"{e.name}: source rename gives two columns the name {name} ({' and '.join(moved)}), "
                          "and a table can't hold both; rename one of them to another name")
    return errors


def _batch_by_problems(e: Entity) -> list[str]:
    """[load] batch_by: a column the source gives as is, on a full or incremental load of a Delta source."""
    s = e.spec
    col = s.get("load", {}).get("batch_by")
    if col is None:
        return []
    src = s.get("source", {})
    if not isinstance(col, str) or col not in e.columns:
        return [f"{e.name}: load batch_by names one contract column"]
    if e.mode not in ("full", "incremental"):
        return [f"{e.name}: load batch_by works for full and incremental loads; dimensions are merged by key"]
    if not any(k in src for k in ("table", "link", "entity")) or "custom" in s.get("step", {}):
        return [f"{e.name}: load batch_by needs a Delta source (table, link or entity) and no custom step"]
    if col in e.derived or col in e.hook_adds or col in e.mode_columns():
        return [f"{e.name}: load batch_by must be a column the source has, not one this entity makes"]
    return []


def _late_and_delete_problems(e: Entity) -> list[str]:
    """[load] lookback and deletes: an incremental load of a Delta source, merged on a key."""
    s, errors = e.spec, []
    load, src = s.get("load", {}), s.get("source", {})
    delta_source = any(k in src for k in ("table", "link", "entity"))
    if "lookback" in load:
        try:
            parse_lookback(load["lookback"])
        except ValueError:
            errors.append(f'{e.name}: load lookback is a duration like "2 hours", "30 minutes" or "3 days" '
                          "(or a whole number for a numeric watermark)")
        if e.mode != "incremental" or not load.get("watermark"):
            errors.append(f"{e.name}: load lookback is for incremental loads with a watermark")
        elif not delta_source:
            errors.append(f"{e.name}: load lookback needs a Delta source (table, link or entity); "
                          "file sources read new files instead of a watermark")
        elif not e.keys:
            errors.append(f"{e.name}: load lookback reads rows again, so it needs [contract] keys for them "
                          "to replace themselves instead of landing twice")
    mode = load.get("deletes", "none")
    if mode not in DELETE_MODES:
        errors.append(f"{e.name}: load deletes must be one of {', '.join(DELETE_MODES)}")
    elif mode != "none":
        if e.mode != "incremental":
            errors.append(f"{e.name}: load deletes is for incremental loads")
        elif not delta_source:
            errors.append(f"{e.name}: load deletes needs a Delta source (table, link or entity) to compare keys with")
        elif not e.keys:
            errors.append(f"{e.name}: load deletes compares keys with the source, so it needs [contract] keys")
        elif "custom" in s.get("step", {}):
            errors.append(f"{e.name}: load deletes can't be used with a custom step, which makes its own rows")
        else:
            made = [k for k in e.keys if k in e.derived or k in e.hook_adds or k in e.key_columns]
            if made:
                errors.append(f"{e.name}: load deletes needs keys the source has; {', '.join(made)} "
                              "is made by this entity")
        if "max_deletes" in load:
            try:
                parse_max_deletes(load["max_deletes"])
            except ValueError:
                errors.append(f'{e.name}: load max_deletes is a share like "50%" or a whole number of keys')
        taken = [c for c in DELETE_COLUMNS if c in s.get("contract", {}).get("columns", {})]
        if mode == "soft" and taken:
            errors.append(f'{e.name}: load deletes = "soft" adds {", ".join(taken)} itself; '
                          "take them out of the contract")
    return errors



def _watermark_problems(e: Entity, available: set[str], wm_renamed: bool) -> list[str]:
    """[load] watermark on an incremental load of a Delta source. A run filters the source on it and saves
    its highest value from the rows it writes; a name either step can't find makes every run quietly
    read all the rows again."""
    load, src = e.spec.get("load", {}), e.spec.get("source", {})
    wm = load.get("watermark") if isinstance(load, dict) else None
    if e.mode != "incremental" or wm is None or not any(k in src for k in ("table", "link", "entity")):
        return []
    if not isinstance(wm, str) or not wm:
        return [f'{e.name}: load watermark takes one column name, like watermark = "modified_at"']
    if wm_renamed and wm not in e.columns:
        return []  # the source's name for it: that message says which name to use
    if wm not in e.columns:
        return [(f"{e.name}: load watermark {wm} isn't a contract column, so no run saves it and every run "
                 "reads all the rows again; name a contract column the source gives, like a modified date")]
    if wm not in available:
        return [(f"{e.name}: load watermark {wm} isn't a column the source gives ({e.name} makes it), so a run "
                 "can't pick out the new rows and reads them all again; name a contract column the source "
                 "gives, like a modified date")]
    return []


def _check_reads(check: dict[str, Any]) -> list[str]:
    """The columns a run's ``_checks`` reads for one [[check]], in the order it tries the kinds: a python
    check reads the rows itself, so none; an expression that doesn't parse is refused on its own."""
    col = check.get("column")
    if check.get("not_null") or check.get("unique") or any(k in check for k in ("exists_in", "accepted_values", "range")):
        return [col] if isinstance(col, str) and col else []
    if isinstance(check.get("expr"), str):
        try:
            return list(dict.fromkeys(sql_expr(check["expr"]).meta.root_names()))
        except Exception:  # noqa: BLE001  # silent-ok: check_expr reports an expression that doesn't parse
            return []
    return []


def _dedupe_problems(e: Entity, rule: Any, available: set[str]) -> list[str]:
    """[[clean]] dedupe_keep = "newest:<column>" (or "oldest:"): the run sorts on the column in the clean step,
    before [[derive]] runs, so it must be one the source gives (or a [[keys]] column, put on the rows first).
    Any word but newest keeps the oldest row, so a typo would quietly keep the wrong one."""
    keep = rule.get("dedupe_keep") if isinstance(rule, dict) else None
    if keep is None:
        return []
    which, _, order = keep.partition(":") if isinstance(keep, str) else ("", "", "")
    if not order:
        return [(f"{e.name}: [[clean]] dedupe_keep doesn't name a column to sort by. Name one after the colon, "
                 'like dedupe_keep = "newest:modified_at"')]
    if which not in DEDUPE_KEEPS:  # the run keeps the last row of a key for newest, and the first for anything else
        return [(f"{e.name}: [[clean]] dedupe_keep starts with {json.dumps(which[:40])}, which isn't newest or oldest, "
                 'so the run would keep the oldest row of each key. Start it with newest: or oldest:, like '
                 'dedupe_keep = "newest:modified_at"')]
    if order not in available and order not in e.key_columns:
        return [(f"{e.name}: [[clean]] dedupe_keep sorts by {order}, which the rows don't have when the clean step "
                "runs (it isn't a source column). Sort by a column the source gives, like dedupe_keep = "
                '"newest:modified_at"')]
    return []


def _scd_list_problems(e: Entity, output: set[str]) -> list[str]:
    """[scd] tracked and type1: lists of columns the dimension writes. A run compares rows on them, and
    fails on a tracked column it can't find (or skips a Type 1 one, so it never updates)."""
    scd = e.spec.get("scd", {})
    if e.mode not in ("scd1", "scd2") or not isinstance(scd, dict):
        return []
    errors = []
    for part, example in (("tracked", '["segment", "city"]'), ("type1", '["email", "name"]')):
        cols = scd.get(part)
        if cols is None:
            continue
        if not isinstance(cols, list) or not all(isinstance(c, str) for c in cols):
            errors.append(f"{e.name}: [scd] {part} takes a list of contract columns, like {part} = {example}")
            continue
        errors += [f"{e.name}: [scd] {part} lists {c}, which isn't a column {e.name} writes; add it to "
                   f"[contract.columns] or take it out of {part}" for c in dict.fromkeys(cols) if c not in output]
    return errors


def entity_name_problem(name: str) -> str | None:
    """Why ``name`` can't name an entity, or None."""
    parts = str(name).split(".")
    if len(parts) not in (2, 3):
        return "name must be <layer>.<table> or <layer>.<schema>.<table>"
    if not all(parts) or _PATH_CHARS.search(name):
        return ("each part of the name needs at least one character, and none can hold / \\ : * ? \" < > | "
                "or a control character")
    if len(name) > MAX_ENTITY_NAME:
        return f"name can be at most {MAX_ENTITY_NAME} characters, so its file name fits on every PC"
    if any(p.rstrip(" .").upper() in _DEVICE_NAMES for p in parts):
        return ("no part of the name can be con, prn, aux, nul, com0 to com9, lpt0 to lpt9 or another name "
                "Windows keeps for devices, even with spaces after it")
    return None

_DELTA_LINE = re.compile(r"^(" + "|".join(delta_profile.TABLE_KEYS) + r")\s*=")
_TOML_HEADER = re.compile(r"^\s*\[")
_TOML_KEY = re.compile(r"^[A-Za-z0-9_\"'-]+\s*=")


def with_delta_choice(text: str, features: str | None, readers: list[str] | None, accepted: list[str]) -> str:
    """The entity file ``text`` with its delta_features, delta_readers and delta_accepted set (each left
    out when None or empty), and every other line as it was. They are top-level keys, so they go after
    the name, before the first [section]. ValueError when the file's own layout of them can't be
    changed line by line (a reader list over several lines): then nothing is changed."""
    lines = text.splitlines()
    first = next((i for i, line in enumerate(lines) if _TOML_HEADER.match(line)), len(lines))
    top = [line for line in lines[:first] if not _DELTA_LINE.match(line.strip())]
    new = ([f"delta_features = {json.dumps(features)}"] if features is not None else []) \
        + ([f"delta_readers = {json.dumps(list(readers))}"] if readers else []) \
        + ([f"delta_accepted = {json.dumps(list(accepted))}"] if accepted else [])
    at = next((i + 1 for i, line in enumerate(top) if re.match(r"^name\s*=", line.strip())), None)
    if at is None:
        keys = [i + 1 for i, line in enumerate(top) if _TOML_KEY.match(line.strip())]
        at = keys[-1] if keys else 0
    top[at:at] = new
    out = "\n".join(top + lines[first:]) + ("\n" if text.endswith("\n") or not text else "")
    before = tomllib.loads(text)
    try:
        after = tomllib.loads(out)
    except tomllib.TOMLDecodeError:
        after = None
    want = {k: v for k, v in before.items() if k not in delta_profile.TABLE_KEYS}
    want |= {k: v for k, v in (("delta_features", features), ("delta_readers", list(readers or []) or None),
                                ("delta_accepted", list(accepted) or None)) if v is not None}
    if after != want:
        raise ValueError("The Delta table features weren't changed, because the entity file sets them in a way "
                         "KratosForge can't change line by line. Put each delta_ setting on one line in the file, "
                         "then choose again.")
    return out


def validate(project: Project, today: dt.date | None = None) -> list[str]:
    """The save gate. Every problem in the project; an empty list means it is clean."""
    today = today or dt.date.today()
    errors: list[str] = list(project.load_errors)
    names = project.layer_names()
    same_layer = project.rules.get("same_layer_reads", "dag")

    def err(entity: str, rule: str, msg: str) -> None:
        if not project.active_exception(entity, rule, today):
            errors.append(f"{entity}: {msg}")

    for e in project.entities.values():
        s = e.spec
        problem = entity_name_problem(e.name)
        if problem:
            errors.append(f"{e.name}: {problem}")
            continue
        if e.layer not in names:
            errors.append(f"{e.name}: layer {e.layer} does not exist")
            continue
        if not s.get("owner"):
            err(e.name, "owner", "needs an owner")
        if e.mode not in LOAD_MODES:
            errors.append(f"{e.name}: load mode must be one of {', '.join(LOAD_MODES)}")
        if not e.columns and not s.get("step"):
            errors.append(f"{e.name}: contract needs at least one column")
        for k in e.keys:
            if k not in e.columns:
                errors.append(f"{e.name}: key {k} is not a contract column")
        if "entity" in s.get("source", {}):
            try:
                keys_mod.source_entity(e)
            except ValueError as exc:
                errors.append(str(exc))
        if isinstance(s.get("source"), dict) and "mirrors" in s["source"]:
            from .external_lineage import mirror_problems  # only entities that name a platform table pay for it

            errors += [f"{e.name}: [source] {m}" for m in mirror_problems(s)]
        for section in ("hooks", "step"):
            part = s.get(section, {})
            reads = part.get("reads", []) if isinstance(part, dict) else []
            if not isinstance(reads, list) or not all(isinstance(r, str) and r for r in reads):
                errors.append(f'{e.name}: [{section}] reads takes a list of entity names, like reads = ["silver.customers"]')
        if e.mode == "incremental" and not s.get("load", {}).get("watermark") and "entity" in s.get("source", {}):
            errors.append(f"{e.name}: incremental loads need a watermark column")
        wm, renames = s.get("load", {}).get("watermark"), s.get("source", {}).get("rename") or {}
        if isinstance(renames, dict) and isinstance(wm, str) and wm in renames and wm not in e.columns:
            errors.append(f"{e.name}: the watermark is a contract column: the source renames {wm} to "
                          f"{renames[wm]}, so use watermark = \"{renames[wm]}\"")
        if e.mode in ("scd1", "scd2"):
            if not e.surrogate_key:
                errors.append(f"{e.name}: dimensions need [scd] surrogate_key")
            if not e.keys:
                errors.append(f"{e.name}: dimensions need a business key in [contract] keys")
            if e.mode == "scd2" and not s.get("scd", {}).get("tracked"):
                errors.append(f"{e.name}: Type 2 dimensions need [scd] tracked columns")
        model = s.get("model", {})
        if not isinstance(model, dict) or not isinstance(model.get("date_column", ""), str):
            errors.append(f'{e.name}: [model] date_column names a date column, like date_column = "date"')
        elif e.date_column:
            if e.mode not in ("scd1", "scd2") or not e.surrogate_key:
                errors.append(f"{e.name}: [model] date_column is for a dimension (scd1 or scd2 with a surrogate key), "
                              "which facts relate to")
            elif str(e.columns.get(e.date_column, "")).lower() not in ("date", "datetime"):
                errors.append(f"{e.name}: [model] date_column {e.date_column} must be a contract column of type date "
                              "or datetime")
        files = s.get("source", {}).get("files", "") or s.get("source", {}).get("landing", "")
        # rooted ("/data", "\\data", "\\\\server") or a drive: on Windows "/data" has no drive, so isn't is_absolute()
        if files and not isinstance(files, str):
            errors.append(f'{e.name}: source files and landing take one path pattern, like files = "landing/orders/*.csv"')
        elif files and (Path(files).is_absolute() or files.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", files)):
            errors.append(f"{e.name}: source path {files} only exists on this PC; put the files in the "
                          f"lakehouse Files area and use a relative path")
        errors += freshness_mod.problems(e.name, s, ENVIRONMENTS)
        errors += objectives_mod.problems(e.name, s, ENVIRONMENTS)
        errors += _batch_by_problems(e)
        errors += _late_and_delete_problems(e)
        errors += [f"{e.name}: {m}" for m in delta_profile.choice_problems(s)]
        own_drift = s.get("contract", {}).get("drift")
        if own_drift is not None and own_drift not in DRIFT_POLICIES:
            errors.append(f"{e.name}: contract drift must be one of {', '.join(DRIFT_POLICIES)}")
        rename = s.get("source", {}).get("rename", {})
        if not isinstance(rename, dict) or not all(isinstance(v, str) for v in rename.values()):
            errors.append(f'{e.name}: source rename maps a source column to a contract column, like {{ cust_id = "customer_id" }}')
        errors += rename_problems(project, e)
        if not isinstance(s.get("contract", {}).get("overwrite_schema", False), bool):
            errors.append(f"{e.name}: contract overwrite_schema is true or false")

        # No mixing: never read a later layer; the same layer only when the layer allows it.
        me = project.layer_index(e.layer)
        allowed = project.layer(e.layer).reads_from
        for r in e.reads():
            if r not in project.entities:
                errors.append(f"{e.name}: reads {r}, which is not a managed entity")
                continue
            other = project.entities[r]
            if other.layer not in names:
                continue
            theirs = project.layer_index(other.layer)
            if theirs > me:
                errors.append(f"{e.name}: reads {r} from a later layer ({other.layer})")
            elif theirs == me and same_layer == "never":
                errors.append(f"{e.name}: reads {r} from its own layer")
            elif theirs < me and allowed and other.layer not in allowed:
                errors.append(f"{e.name}: layer {e.layer} may only read from {', '.join(allowed)}, not {other.layer}")

        # Required checks for the layer.
        have = set()
        for c in s.get("check", []):
            if c.get("column") in e.keys and c.get("not_null"):
                have.add("key_not_null")
            if c.get("column") in e.keys and c.get("unique"):
                have.add("key_unique")
        if e.mode in ("scd1", "scd2"):
            have |= {"key_not_null", "key_unique"}
        for req in project.layer(e.layer).required_checks:
            if req not in have:
                err(e.name, req, f"layer {e.layer} requires a {req.replace('_', ' ')} check on the key")

        # Columns used must exist upstream: catches renames, deletes and typos. A column the source entity
        # makes but leaves out of its contract isn't in its table: reading it is said once, by name, below.
        available = source_columns(project, e)
        not_written = upstream_dropped(project, e)
        seen = available | set(not_written)
        read_in: list[str] = []  # columns read from the rows as the source gives them
        produced: set[str] = set()
        # Types too, where they are known: an expression that parses can still fail on its columns' types.
        typed, contract_types = _derive_types(project, e), _known_types(e.columns)
        hooks = s.get("hooks", {})
        rewritten = bool(s.get("step")) or (isinstance(hooks, dict) and bool({"after_clean", "before_write"} & set(hooks)))
        looked_up = {lk.get("as") for lk in s.get("lookup", []) if isinstance(lk, dict)}
        for d in s.get("derive", []):
            col = d.get("column")
            expr = d.get("expr", "")
            problems = check_expr(expr, seen | produced)
            errors += [f"{e.name}: derive {col}: {m}" for m in problems]
            if not problems:
                read_in += [c for c in sql_expr(expr).meta.root_names() if c not in produced]
            got = None if problems else expr_type(expr, typed)
            if got == "types":
                errors.append(f"{e.name}: [[derive]] {col} {_mixed_types(expr, typed)}")
            elif got == "pattern":
                errors.append(f"{e.name}: [[derive]] {col} has a pattern that isn't a valid regular expression. "
                              "Fix the pattern")
            elif (isinstance(got, pl.DataType) and col in contract_types and not rewritten and col not in looked_up
                  and not _stores_as(got, contract_types[col])):
                errors.append(f"{e.name}: [[derive]] {col} gives {_kind(got)}, which can't be stored as "
                              f"its contract type {e.columns[col]}. Change the expression or the contract "
                              f"type of {col}")
            if isinstance(got, pl.DataType):
                typed[col] = got
            else:
                typed.pop(col, None)
            produced.add(col)
        for c in s.get("clean", []):
            col = c.get("column")
            # The clean step skips a column the rows don't have, so a dropped one isn't refused here.
            if col and col not in seen:
                errors.append(f"{e.name}: clean rule uses unknown column {col}")
            errors += _dedupe_problems(e, c, seen)
            order = c.get("dedupe_keep") if isinstance(c, dict) else None
            if isinstance(order, str):
                read_in.append(order.partition(":")[2])
        if not s.get("step") and s.get("source"):
            missing = set(e.columns) - available - produced - set(e.hook_adds) - e.mode_columns()
            read_in += sorted(missing)
            for c in sorted(missing - set(not_written)):
                errors.append(f"{e.name}: contract column {c} is not in the source and nothing derives it")
        output = set(e.columns) | produced | set(e.hook_adds) | e.mode_columns()
        # A check on such a column is refused on its own, by its name, below. So is a [catalog.columns] entry
        # for one (mesh.validate_catalog).
        check_reads = {col for c in s.get("check", []) if isinstance(c, dict) for col in _check_reads(c)}
        catalog = s.get("catalog")
        described = set((catalog.get("columns") or {}) if isinstance(catalog, dict) else {})
        errors += _unwritten_problems(e, read_in_derives(s) | check_reads | described, rewritten)
        wm_renamed = isinstance(renames, dict) and isinstance(wm, str) and wm in renames
        errors += _watermark_problems(e, seen, wm_renamed)  # reading a dropped one is said on its own
        # Checks, and a dimension's merge after them, see only the rows _contract_out leaves.
        before = available | produced | set(e.hook_adds) | (set(e.columns) if rewritten else set())
        checked = e.checked_columns(before)
        errors += _scd_list_problems(e, checked)
        for c in s.get("check", []):
            dropped = [col for col in _check_reads(c) if col in output and col not in checked]
            label = c.get("name") or c.get("column") or repr(c.get("expr"))  # as the run names it, or its expression
            for col in dropped:
                if col in e.made_on_write() and col not in before:
                    errors.append(f"{e.name}: [[check]] {label} uses {col}, which the run adds when it writes the "
                                  "table, after checks. Check a column the rows have before the write instead")
                else:
                    errors.append(f"{e.name}: [[check]] {label} uses {col}, which isn't in [contract.columns], so the "
                                  f"run drops it before checks. Add {col} to the contract or check a contract column")
            if "expr" in c:
                problems = check_expr(c["expr"], output)
                errors += [f"{e.name}: check {c.get('name', '')}: {m}" for m in problems]
                # A check runs on the output contract's rows, so its columns have the contract's types.
                why = None if problems or dropped else check_expr_type(c["expr"], contract_types)
                if why:
                    errors.append(f"{e.name}: [[check]] {c.get('name') or repr(c['expr'])} {why}")
            if c.get("column") and c["column"] not in output:
                errors.append(f"{e.name}: check on unknown column {c['column']}")
            if c.get("on_fail", "stop") not in ("stop", "quarantine", "warn"):
                errors.append(f"{e.name}: on_fail must be stop, quarantine or warn")
            if "exists_in" in c:
                tgt, col = c["exists_in"].rsplit(".", 1)
                if tgt in project.entities and col not in project.entities[tgt].columns:
                    errors.append(f"{e.name}: check exists_in {c['exists_in']}: no such column")
        for lk in s.get("lookup", []):
            dim = project.entities.get(lk.get("dim", ""))
            if dim and dim.mode not in ("scd1", "scd2"):
                errors.append(f"{e.name}: lookup {dim.name} is not a dimension")
            for col in (lk.get("on"), lk.get("at")):
                if col and col not in seen | produced:
                    errors.append(f"{e.name}: lookup uses unknown column {col}")
                elif col and col not in produced:
                    read_in.append(col)
        read_in += [c for k in keys_mod.entity_keys(e) for c in k["business_key"] if isinstance(c, str)]
        errors += [_reads_dropped(e, c, not_written) for c in dict.fromkeys(read_in) if c in not_written]

        # Custom Python: importable, right signature, an owner and a test.
        for kind, ref, settings in e.python_refs():
            problem = check_python(ref)
            if problem:
                errors.append(f"{e.name}: {kind} {ref}: {problem}")
            if not settings.get("owner"):
                err(e.name, "custom_code_owner", f"{kind} {ref} needs an owner")
            test = settings.get("test")
            if not test or not (project.root / test.split("::")[0]).exists():
                err(e.name, "custom_code_test", f"{kind} {ref} needs a test")

    errors += keys_mod.validate_keys(project, today)
    errors += mesh_mod.validate(project)

    cycle = find_cycle(project)
    if cycle:
        errors.append("dependency cycle: " + " -> ".join(cycle))

    for x in project.exceptions:
        exp = str(x.get("expires", "permanent"))
        if exp != "permanent":
            try:
                if dt.date.fromisoformat(exp) < today:
                    errors.append(f"{x.get('entity')}: exception for {x.get('rule')} expired on {exp}")
            except ValueError:
                errors.append(f"{x.get('entity')}: exception expiry {exp} is not a date")
        if not x.get("reason") or not x.get("approver"):
            errors.append(f"{x.get('entity')}: exception for {x.get('rule')} needs a reason and an approver")
    return list(dict.fromkeys(errors))


def _graph(project: Project) -> dict[str, list[str]]:
    return {n: [r for r in e.reads() if r in project.entities and r != n] for n, e in project.entities.items()}


def find_cycle(project: Project) -> list[str] | None:
    # Depth first with an explicit stack, not recursion: a chain of thousands of entities is fine.
    graph = _graph(project)
    state: dict[str, int] = {}
    for root in sorted(graph):
        if root in state:
            continue
        state[root] = 1
        stack, todo = [root], [iter(graph[root])]
        while todo:
            for m in todo[-1]:
                if state.get(m) == 1:
                    return stack[stack.index(m):] + [m]
                if m not in state:
                    state[m] = 1
                    stack.append(m)
                    todo.append(iter(graph[m]))
                    break
            else:
                state[stack.pop()] = 2
                todo.pop()
    return None


def run_order(project: Project) -> list[str]:
    # Upstream first: each entity after everything it reads (an explicit stack, as in find_cycle).
    graph = _graph(project)
    out: list[str] = []
    seen: set[str] = set()
    for root in sorted(graph, key=lambda n: (project._layer_pos(project.entities[n]), n)):
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(graph[root]))]
        while stack:
            n, todo = stack[-1]
            for m in todo:
                if m not in seen:
                    seen.add(m)
                    stack.append((m, iter(graph[m])))
                    break
            else:
                stack.pop()
                out.append(n)
    return out


def impact(project: Project, entity: str) -> list[str]:
    """Everything downstream of an entity, nearest first."""
    reads = {n: set(e.reads()) for n, e in project.entities.items()}  # once, not again at every step of a long chain
    out: list[str] = []
    found: set[str] = set()
    frontier = [entity]
    while frontier:
        nxt = []
        for f in frontier:
            for n in project.entities:
                if f in reads[n] and n not in found and n != entity:
                    out.append(n)
                    found.add(n)
                    nxt.append(n)
        frontier = nxt
    return out


def prod_name(project: Any) -> str:
    """What a person types to confirm a change to Prod: its workspace's name, else its id (WR-250)."""
    cfg = project.environments.get("prod", {}) or {}
    return str(cfg.get("workspace_name") or cfg.get("workspace_id") or "Prod")


def prod_typed(project: Any, env: str, confirm_name: str, doing: str, nothing: str) -> None:
    """Refuse a change to Prod unless ``confirm_name`` is its workspace's name exactly, as Prod writes ask
    (WR-250, the product owner's card 2026-11-19). ``confirm_name`` is a guard parameter, so the audit line
    is written before the change runs (audit.fails_closed)."""
    if env != "prod":
        return
    name = prod_name(project)
    if confirm_name != name:
        raise PermissionError(f"{name} is the Prod workspace, so {doing} runs only after you type its name to confirm. "
                              f"{nothing}")
