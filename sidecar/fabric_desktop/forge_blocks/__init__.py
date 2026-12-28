"""Forge Blocks: reusable, configurable engineering components that write readable notebook code.

A Forge Block is a folder in ``blocks/``: ``block.json`` (what it does, its parameters, inputs and
outputs, tests, limits; schema ``kratosforge/forge-block@1``, docs/forge-blocks/component-spec.md) and
one template per engine (``polars.tmpl``, ``duckdb.tmpl``, ``pyspark.tmpl``) in the closed template
language of ``render.py``.

The same definition serves every way in: the notebook's block panel, the ``fabric-desktop blocks``
command, the local API for AI agents, and Academy lessons. ``configure`` checks a configuration and
``generate`` turns it into notebook cells. The code it writes is ordinary Polars, DuckDB or PySpark,
with no KratosForge import, so it runs wherever its engine runs; its first line is a comment that
names the block, version, engine and settings, so the panel can reopen it and a template update can
offer, never force, a newer version.

Nothing here runs code, reads data or writes files: ``verify.py`` runs a block's tests and
``library.py`` keeps saved assets.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

from . import render as _render

SCHEMA = "kratosforge/forge-block@1"
ENGINES = {
    "polars": "Polars",
    "duckdb": "DuckDB",
    "pyspark": "PySpark",
}
# Where code can run, grouped by platform. Status per block comes from verification.json (recorded runs)
# and the block's own ``partial``/``unsupported`` notes; anything else is "unverified". A runtime a block
# doesn't list in its block.json is still shown for its engine (unverified), so every block says how it
# carries to each platform. KratosForge writes the code; each platform runs it.
PLATFORMS = {"this_pc": "This PC", "fabric": "Microsoft Fabric", "databricks": "Databricks", "snowflake": "Snowflake"}
RUNTIMES = {
    "local_polars": {"label": "This PC: Polars", "engine": "polars", "platform": "this_pc", "cloud": False},
    "local_duckdb": {"label": "This PC: DuckDB", "engine": "duckdb", "platform": "this_pc", "cloud": False},
    "local_spark": {"label": "This PC: Apache Spark 4.1 (if installed)", "engine": "pyspark", "platform": "this_pc", "cloud": False},
    "fabric_python": {"label": "Fabric Python notebook", "engine": "polars|duckdb", "platform": "fabric", "cloud": True},
    "fabric_spark": {"label": "Fabric Spark (Runtime 2.0)", "engine": "pyspark", "platform": "fabric", "cloud": True},
    "databricks_python": {"label": "Databricks notebook, Python (%pip install the engine)", "engine": "polars|duckdb",
                          "platform": "databricks", "cloud": True},
    "databricks_spark": {"label": "Databricks (classic or serverless)", "engine": "pyspark", "platform": "databricks", "cloud": True},
    "snowflake_python": {"label": "Snowflake Notebook on Container Runtime (pip install the engine; needs an external "
                                  "access integration)", "engine": "polars|duckdb", "platform": "snowflake", "cloud": True},
    "snowflake_spark": {"label": "Snowflake, Snowpark Connect for Spark (not every PySpark API is supported)",
                        "engine": "pyspark", "platform": "snowflake", "cloud": True},
}
STATUSES = ("verified", "partial", "unverified", "unsupported")
CATEGORIES = {
    "ingestion": "Data ingestion",
    "cleansing": "Data cleansing",
    "transformation": "Data transformation",
    "quality": "Data quality",
    "keys": "Key management",
    "incremental": "Incremental processing",
    "modeling": "Dimensional modeling",
    "operations": "Operational engineering",
}
PARAM_TYPES = ("dataframe", "variable", "column", "columns", "text", "texts", "int", "number", "bool", "option")
_ID = re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+")
_VERSION = re.compile(r"\d+\.\d+\.\d+")
MAX_TEXT = 256
MAX_LIST = 64
MAX_VALUES = 500
MARKER = "# kratosforge:block "


class BlockError(ValueError):
    """A block definition that breaks the spec (caught by tests before it ships)."""


@dataclass(frozen=True)
class Block:
    data: dict[str, Any]
    templates: dict[str, list[Any]]  # engine -> parsed template

    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def version(self) -> str:
        return self.data["version"]

    @property
    def params(self) -> list[dict[str, Any]]:
        return self.data["parameters"]

    def options(self) -> dict[str, list[str]]:
        return {p["name"]: list(p["options"]) for p in self.params if p["type"] == "option"}


def _blocks_root() -> Any:
    return resources.files(__package__) / "blocks"


@cache
def _load_all() -> dict[str, Block]:
    out: dict[str, Block] = {}
    for folder in sorted(_blocks_root().iterdir(), key=lambda p: p.name):
        if not folder.is_dir() or folder.name.startswith(("_", ".")):
            continue
        data = json.loads((folder / "block.json").read_text(encoding="utf-8"))
        block = _check(data, folder)
        if block.id in out:
            raise BlockError(f"two blocks have the id {block.id}")
        if folder.name != block.id:
            raise BlockError(f"block {block.id} is in folder {folder.name}; the folder must be named after the id")
        out[block.id] = block
    return out


def _check(data: dict[str, Any], folder: Any) -> Block:
    """Check a definition against the spec; return it with its templates parsed."""
    def need(cond: bool, what: str) -> None:
        if not cond:
            raise BlockError(f"{data.get('id', folder.name)}: {what}")

    need(data.get("schema") == SCHEMA, f"schema must be {SCHEMA}")
    need(isinstance(data.get("id"), str) and bool(_ID.fullmatch(data["id"])), "id must look like category.name")
    need(isinstance(data.get("version"), str) and bool(_VERSION.fullmatch(data["version"])), "version must be x.y.z")
    for key in ("name", "description", "purpose", "performance", "security", "owner", "license", "error_handling"):
        need(isinstance(data.get(key), str) and data[key].strip() != "", f"{key} is required")
    need(data.get("category") in CATEGORIES, f"category must be one of {sorted(CATEGORIES)}")
    for key in ("tags", "learning_objectives", "limitations"):
        need(isinstance(data.get(key), list) and all(isinstance(t, str) and t for t in data[key]) and data[key] != [],
             f"{key} must be a non-empty list of text")
    for key in ("inputs", "outputs"):
        need(isinstance(data.get(key), list) and data[key] != [], f"{key} must be a non-empty list")
        for io in data[key]:
            need(isinstance(io, dict) and isinstance(io.get("name"), str) and isinstance(io.get("description"), str)
                 and io.get("kind") in ("dataframe", "dict", "value"), f"each of {key} needs name, kind, description")
    params: list[dict[str, Any]] = data.get("parameters") or []
    need(isinstance(params, list) and params != [], "parameters must be a non-empty list")
    names: set[str] = set()
    for p in params:
        need(isinstance(p, dict) and isinstance(p.get("name"), str) and bool(_render.PY_IDENT.fullmatch(p["name"])),
             "each parameter needs a name")
        need(p["name"] not in names, f"parameter {p['name']} appears twice")
        names.add(p["name"])
        need(p.get("type") in PARAM_TYPES, f"parameter {p['name']} type must be one of {PARAM_TYPES}")
        need(isinstance(p.get("label"), str) and isinstance(p.get("help"), str), f"parameter {p['name']} needs label and help")
        if p["type"] == "option":
            need(isinstance(p.get("options"), list) and p["options"] != []
                 and all(isinstance(o, str) and _render.PY_IDENT.fullmatch(o) for o in p["options"]),
                 f"parameter {p['name']} needs options that are plain words")
        if "default" in p:
            errs = _param_errors(p, p["default"], None)
            need(not errs, f"parameter {p['name']} default is invalid: {errs}")
    impls: dict[str, Any] = data.get("implementations") or {}
    need(isinstance(impls, dict) and impls != {} and set(impls) <= set(ENGINES), f"implementations must name engines from {sorted(ENGINES)}")
    templates: dict[str, list[Any]] = {}
    for engine, impl in impls.items():
        need(isinstance(impl, dict) and isinstance(impl.get("dependencies"), list), f"{engine} needs dependencies")
        need(isinstance(impl.get("runtimes"), list) and set(impl["runtimes"]) <= set(RUNTIMES), f"{engine} runtimes unknown")
        for k in ("partial", "unsupported"):
            need(isinstance(impl.get(k, {}), dict) and set(impl.get(k, {})) <= set(RUNTIMES), f"{engine} {k} must map runtimes to reasons")
        text = (folder / f"{engine}.tmpl").read_text(encoding="utf-8")
        try:
            nodes = _render.parse(text)
        except _render.TemplateError as exc:
            raise BlockError(f"{data['id']} {engine}.tmpl: {exc}") from exc
        unknown = _render.names_used(nodes) - names - {f"{p['name']}__many" for p in params if p["type"] == "columns"}
        need(not unknown, f"{engine}.tmpl uses names that aren't parameters: {sorted(unknown)}")
        templates[engine] = nodes
    tests = data.get("tests")
    need(isinstance(tests, list) and len(tests) >= 2, "a block needs at least two tests")
    example = data.get("example")
    need(isinstance(example, dict) and isinstance(example.get("config"), dict), "example.config is required")
    need(isinstance(data.get("expected_results"), str), "expected_results is required")
    need(isinstance(data.get("academy", []), list), "academy must be a list of lesson ids")
    return Block(data, templates)


def catalog() -> list[dict[str, Any]]:
    """Every standard block, for search and the panel's list: no templates or tests."""
    keep = ("id", "version", "name", "description", "category", "tags", "purpose", "academy")
    out = []
    for b in _load_all().values():
        item = {k: b.data.get(k) for k in keep}
        item["category_label"] = CATEGORIES[b.data["category"]]
        item["engines"] = list(b.data["implementations"])
        item["compatibility"] = compatibility(b.id)
        out.append(item)
    return out


def search(query: str, category: str = "") -> list[dict[str, Any]]:
    """Blocks whose name, description, tags or id hold every word of ``query`` (any order, any case)."""
    words = [w for w in (query or "").lower().split() if w][:10]
    out = []
    for item in catalog():
        if category and item["category"] != category:
            continue
        hay = " ".join([item["id"], item["name"], item["description"], " ".join(item["tags"]), item["category_label"]]).lower()
        if all(w in hay for w in words):
            out.append(item)
    return out


def get(block_id: str) -> Block:
    try:
        return _load_all()[block_id]
    except KeyError:
        raise KeyError(f"There's no block {block_id!r}.") from None


def describe(block_id: str) -> dict[str, Any]:
    """Everything about a block that a panel, CLI or agent needs, without its tests."""
    b = get(block_id)
    out = {k: v for k, v in b.data.items() if k not in ("tests", "schema")}
    out["category_label"] = CATEGORIES[b.data["category"]]
    out["compatibility"] = compatibility(block_id)
    return out


def _param_errors(p: dict[str, Any], value: Any, columns: list[str] | None) -> list[str]:
    t = p["type"]
    if t in ("dataframe", "variable"):
        if not isinstance(value, str) or not _render.PY_IDENT.fullmatch(value) or _is_keyword(value):
            return ["Use a Python name: letters, digits and _, not starting with a digit."]
        return []
    if t == "column":
        return _text_errors(value, columns, column=True)
    if t == "columns":
        if not isinstance(value, list) or not value:
            return ["Pick at least one column."]
        if len(value) > MAX_LIST:
            return [f"Pick at most {MAX_LIST} columns."]
        errs = [e for v in value for e in _text_errors(v, columns, column=True)]
        if len(set(value)) != len(value):
            errs.append("A column is picked twice.")
        return errs
    if t == "text":
        return _text_errors(value, None, column=False)
    if t == "texts":
        if not isinstance(value, list) or not value:
            return ["Add at least one value."]
        if len(value) > MAX_VALUES:
            return [f"Use at most {MAX_VALUES} values."]
        return sorted({e for v in value for e in _text_errors(v, None, column=False)})
    if t == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            return ["Use a whole number."]
        return _range_errors(p, value)
    if t == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or value in (float("inf"), float("-inf")):
            return ["Use a number."]
        return _range_errors(p, value)
    if t == "bool":
        return [] if isinstance(value, bool) else ["Use yes or no."]
    if t == "option":
        return [] if value in p["options"] else [f"Pick one of: {', '.join(p['options'])}."]
    return ["Unknown parameter type."]


def _is_keyword(name: str) -> bool:
    import keyword
    return keyword.iskeyword(name)


def _text_errors(value: Any, columns: list[str] | None, column: bool) -> list[str]:
    if not isinstance(value, str) or (column and not value):
        return ["Use text."] if not column else ["Pick a column."]
    if len(value) > MAX_TEXT:
        return [f"Use at most {MAX_TEXT} characters."]
    if any(ord(c) < 32 for c in value) or "\x7f" in value:
        return ["Line breaks and control characters can't be used."]
    if column and columns is not None and value not in columns:
        return [f"There's no column {value!r} in the data."]
    return []


def _range_errors(p: dict[str, Any], value: float) -> list[str]:
    if "min" in p and value < p["min"]:
        return [f"Use {p['min']} or more."]
    if "max" in p and value > p["max"]:
        return [f"Use {p['max']} or less."]
    return []


def configure(block_id: str, config: dict[str, Any], columns: list[str] | None = None) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """(full configuration with defaults filled in, {parameter: [problems]}). ``columns``, when known,
    are the source data's columns, so a column that isn't there is caught before any code is written."""
    b = get(block_id)
    if not isinstance(config, dict):
        return {}, {"": ["The settings must be an object."]}
    unknown = sorted(set(config) - {p["name"] for p in b.params})
    errors: dict[str, list[str]] = {}
    if unknown:
        errors[""] = [f"Unknown setting: {', '.join(unknown)}."]
    full: dict[str, Any] = {}
    for p in b.params:
        if p["name"] in config:
            value = config[p["name"]]
        elif "default" in p:
            value = p["default"]
        elif p.get("required", True):
            errors[p["name"]] = ["This is required."]
            continue
        else:
            value = None
        if value is None and not p.get("required", True):
            full[p["name"]] = None
            continue
        errs = _param_errors(p, value, columns)
        if errs:
            errors[p["name"]] = errs
        else:
            full[p["name"]] = value
    return full, errors


def generate(block_id: str, config: dict[str, Any], engine: str, columns: list[str] | None = None) -> dict[str, Any]:
    """Notebook cells for a block: a Markdown cell that says what it does, then the code cell.

    Returns {"cells", "code", "engine", "block", "version", "dependencies", "compatibility", "config"}.
    Raises ValueError with every problem when the configuration doesn't check out: no code is written
    from a configuration that hasn't passed ``configure``."""
    b = get(block_id)
    if engine not in b.templates:
        raise ValueError(f"{b.data['name']} has no {ENGINES.get(engine, engine)} version. It has: "
                         f"{', '.join(ENGINES[e] for e in b.templates)}.")
    full, errors = configure(block_id, config, columns)
    if errors:
        raise ValueError("; ".join(f"{k or 'settings'}: {' '.join(v)}" for k, v in errors.items()))
    values = dict(full)
    for p in b.params:  # derived: whether a column list has more than one column
        if p["type"] == "columns":
            values[f"{p['name']}__many"] = len(full.get(p["name"]) or []) > 1
    clashes = _name_clashes(b, values)
    if clashes:
        raise ValueError("; ".join(f"{k}: {v}" for k, v in clashes.items()))
    body = _render.render(b.templates[engine], values, b.options()).strip("\n") + "\n"
    head = (f"{MARKER}id={b.id} version={b.version} engine={engine} "
            f"config={_render._json_comment(full)}\n"
            f"# {b.data['name']} ({ENGINES[engine]}). Generated by a KratosForge Forge Block; edit it freely.\n")
    code = head + body
    impl = b.data["implementations"][engine]
    md = (f"### {b.data['name']}\n\n{b.data['description']}\n\n"
          f"**Why:** {b.data['purpose']}\n\n"
          f"**Engine:** {ENGINES[engine]}. **Needs:** {', '.join(impl['dependencies']) or 'nothing extra'}.")
    return {
        "block": b.id, "version": b.version, "engine": engine, "config": full, "code": code,
        "dependencies": list(impl["dependencies"]),
        "compatibility": compatibility(block_id).get(engine, {}),
        "cells": [{"type": "markdown", "source": md, "meta": {}},
                  {"type": "code", "source": code, "meta": {"forge_block": {"id": b.id, "version": b.version, "engine": engine}}}],
    }


_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_SQL_CALLS = {"sql", "query", "execute"}


def _name_steps(code: str) -> tuple[list[tuple[set[str], set[str], set[str]]], list[tuple[set[str], set[str]]]]:
    """(names read, names bound, words in SQL text) at notebook level for each top-level statement,
    in order, and (names local to a function or comprehension, names it reads) for each of those.
    SQL text can read notebook variables by name (DuckDB), and its words are kept apart
    because most of them (aliases, keywords) aren't variables.
    A function's free names count as read where it is called. Names that live only inside a function
    or a comprehension stay there."""
    def names(node: ast.AST, reads: set[str], binds: set[str], sql: set[str]) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda,
                             ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            inner_r: set[str] = set()
            inner_b: set[str] = set()
            for child in ast.iter_child_nodes(node):
                names(child, inner_r, inner_b, sql)
            local = inner_b | _args(node)
            scopes.append((local, inner_r))
            outside = inner_r - local
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                binds.add(node.name)
                free[node.name] = outside  # read when it is called
            else:
                reads |= outside
            return
        if isinstance(node, ast.Name):
            (binds if isinstance(node.ctx, ast.Store) else reads).add(node.id)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _SQL_CALLS:
            for arg in node.args[:1]:
                for part in ast.walk(arg):
                    if isinstance(part, ast.Constant) and isinstance(part.value, str):
                        sql.update(_WORD.findall(part.value))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            binds.update((a.asname or a.name).split(".")[0] for a in node.names)
        for child in ast.iter_child_nodes(node):
            names(child, reads, binds, sql)

    def _args(fn: ast.AST) -> set[str]:
        a = getattr(fn, "args", None)
        if not isinstance(a, ast.arguments):
            return set()
        extra = [x for x in (a.vararg, a.kwarg) if x]
        return {x.arg for x in (a.posonlyargs + a.args + a.kwonlyargs + extra)}

    free: dict[str, set[str]] = {}
    scopes: list[tuple[set[str], set[str]]] = []
    steps = []
    for stmt in ast.parse(code).body:
        reads: set[str] = set()
        binds: set[str] = set()
        sql: set[str] = set()
        names(stmt, reads, binds, sql)
        for f in list(reads):
            reads |= free.get(f, set())
        steps.append((reads, binds, sql))
    return steps, scopes


def _name_clashes(b: Block, values: dict[str, Any]) -> dict[str, str]:
    """{parameter: problem} for a data or result name that would mix with a name the block's own code
    uses, or that two results share. The code is drawn with stand-in names, and a name is refused when
    some read would find the other one's value (your data or result after the code's own value
    replaced it, or the code's own value after your result replaced it), when the code replaces your
    result, when a result hides a module the code imports, or when a helper's own variable hides your
    data. Each would make the result wrong without any error. A result may take its own input's name
    (orders = dedupe(orders)) when nothing reads the input after the result is written. Every engine is
    checked, so a name that works keeps working after an engine switch."""
    named = [p for p in b.params if p["type"] in ("dataframe", "variable") and values.get(p["name"])]
    stand_in = {p["name"]: f"_fb_name_{i}_" for i, p in enumerate(named)}
    problems: dict[str, str] = {}
    seen: dict[str, str] = {}
    for p in named:
        v = values[p["name"]]
        if p["type"] == "variable" and v in seen:  # two results, one name
            problems[p["name"]] = f"{seen[v]} already uses the name {v!r}. Pick another name."
        if p["type"] == "variable":
            seen.setdefault(v, p.get("label", p["name"]))
    for text in b.templates.values():
        try:
            code = _render.render(text, {**values, **stand_in}, b.options())
            steps, local_scopes = _name_steps(code)
        except SyntaxError:
            continue  # the tests catch code that doesn't parse
        imported = {(n.asname or n.name).split(".")[0] for node in ast.walk(ast.parse(code))
                    if isinstance(node, (ast.Import, ast.ImportFrom)) for n in node.names}
        for p in named:
            real, x = values[p["name"]], stand_in[p["name"]]
            # another data or result setting with the same name counts as the code's own name here
            own = {real} | {stand_in[q["name"]] for q in named if q is not p and values[q["name"]] == real}
            binds = [(i, who) for i, (_, w, _) in enumerate(steps) for who, ns in (("own", own), ("you", {x})) if ns & w]
            # a word in SQL text counts as the code reading its own variable only when the code binds one
            own_sql = any(w == "own" for _, w in binds)
            reads = [(i, who) for i, (r, _, q) in enumerate(steps) for who, ns in (("own", own), ("you", {x}))
                     if ns & r or (real in q and (who == "you" or own_sql)) or (who == "you" and x in q)]
            # a statement reads before it binds, so a read sees the last bind of an earlier statement
            mixed = any([w for i, w in binds if i < j][-1:] not in ([], [who]) for j, who in reads)
            lost = any(w == "you" for _, w in binds) and binds[-1][1] != "you"  # your result overwritten
            hides = real in imported and any(w == "you" for _, w in binds)  # later cells would lose the module
            shadowed = any(real in local and x in used for local, used in local_scopes)  # a helper's own variable
            if mixed or lost or hides or shadowed:
                problems.setdefault(p["name"], f"This block's code uses the name {real!r} for its own work. Pick another name.")
    return problems


def read_marker(code: str) -> dict[str, Any] | None:
    """The block, version, engine and configuration from a generated cell's first line, or None.
    The configuration is only ever re-checked with ``configure`` before it is used again."""
    first = code.split("\n", 1)[0]
    if not first.startswith(MARKER):
        return None
    m = re.fullmatch(r"id=(\S+) version=(\S+) engine=(\S+) config=(\{.*\})", first[len(MARKER):])
    if not m:
        return None
    try:
        config = json.loads(m.group(4))
    except ValueError:
        return None
    if not isinstance(config, dict):
        return None
    return {"id": m.group(1), "version": m.group(2), "engine": m.group(3), "config": config}


_RANK = {"verified": 3, "partial": 2, "unverified": 1, "unsupported": 0}


def portability(block_id: str) -> dict[str, dict[str, Any]]:
    """{platform: {"status", "engines": {engine: status}, "runtimes": [...]}}: how a block carries to each
    platform. A platform's status is its best runtime's, so "verified" on Fabric means some Fabric runtime
    has a recorded green run; each engine's own status is listed beside it."""
    out: dict[str, dict[str, Any]] = {p: {"label": label, "status": "unsupported", "engines": {}, "runtimes": []}
                                      for p, label in PLATFORMS.items()}
    for engine, rows in compatibility(block_id).items():
        for rt, row in rows.items():
            slot = out[row["platform"]]
            slot["runtimes"].append({"runtime": rt, "engine": engine, **row})
            best = slot["engines"].get(engine)
            if best is None or _RANK[row["status"]] > _RANK[best]:
                slot["engines"][engine] = row["status"]
            if _RANK[row["status"]] > _RANK[slot["status"]]:
                slot["status"] = row["status"]
    return out


def matrix() -> list[dict[str, Any]]:
    """Every block's portability, one row per block: {"id", "name", "category", platform: status, ...}."""
    rows = []
    for item in catalog():
        p = portability(item["id"])
        rows.append({"id": item["id"], "name": item["name"], "category": item["category"],
                     **{plat: p[plat]["status"] for plat in PLATFORMS},
                     "engines": {plat: p[plat]["engines"] for plat in PLATFORMS}})
    return rows


@cache
def _verification() -> dict[str, Any]:
    path = resources.files(__package__) / "verification.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return data.get("results", {})


def compatibility(block_id: str) -> dict[str, dict[str, dict[str, Any]]]:
    """{engine: {runtime: {"status", "label", "platform", "note"}}}: verified only where a recorded test run
    passed on that runtime; partial where a run is recorded and the block states a difference there;
    unsupported where the block says so; unverified everywhere else, including every runtime of the engine
    the block doesn't list."""
    b = get(block_id)
    recorded = _verification().get(f"{b.id}@{b.version}", {})
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for engine, impl in b.data["implementations"].items():
        rows: dict[str, dict[str, Any]] = {}
        listed = list(impl["runtimes"])
        others = [rt for rt, r in RUNTIMES.items() if engine in str(r["engine"]).split("|") and rt not in listed]
        for rt in listed + others:
            row = {"label": RUNTIMES[rt]["label"], "platform": RUNTIMES[rt]["platform"], "status": "unverified",
                   "note": "Not run on this runtime yet."}
            rec = recorded.get(engine, {}).get(rt)
            ran = bool(rec and rec.get("status") == "verified")
            if rt in impl.get("unsupported", {}):
                row.update(status="unsupported", note=impl["unsupported"][rt])
            elif rt in impl.get("partial", {}):
                # A stated difference becomes "partial" only once a run there is recorded; until then the
                # runtime stays unverified and the note says what to expect.
                row.update(status="partial" if ran else "unverified",
                           note=impl["partial"][rt] if ran else f"Not run on this runtime yet. Expected difference: {impl['partial'][rt]}")
            elif ran:
                row.update(status="verified", note=f"{rec.get('tests', 0)} tests passed on {rec.get('engine_version', '?')} ({rec.get('date', '?')}).")
            rows[rt] = row
        out[engine] = rows
    return out
