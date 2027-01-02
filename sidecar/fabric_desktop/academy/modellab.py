"""Semantic model definition exercises: the ``model_lab`` adapter (WR-881, DP-600).

A semantic model in a Power BI project (``.pbip``) or in Git is a folder of text files: TMDL under
``<name>.SemanticModel/definition/`` (or just ``definition/``), a ``definition.pbism``, and beside it a
report's ``definition.pbir`` and the project's ``.pbip``. A ``.pbids`` file is a JSON connection file.
The exercise's ``definition`` maps those paths to files in its folder: the project the learner starts
from. The learner's answer (the exercise's ``starter``, such as ``changes.tmdl``) is a change set over
it, one section per file::

    // Lines before the first section are notes.
    // file: definition/tables/Sales.tmdl
    table Sales
        measure 'Total Sales' = SUM(Sales[Amount])
    // delete: definition/tables/Old.tmdl

A ``file`` section gives the file its whole new text; ``delete`` removes it. Nothing is written to disk
and nothing in the files runs: TMDL is read by KratosForge's own reader (tmdl.py, the one Apache Ossie
export and the semantic model tools use), JSON with the standard parser, both with size and depth limits.
DAX and M expressions are compared as text, never evaluated.

Checks (``validation``), every name compared without regard to case, as Power BI does:

    definition_reads   every TMDL file reads with nothing left out, the JSON files parse, the TMDL sits in
                       one definition folder, and the model has a table
    objects_present    ``objects``: ``{kind, name, table?}`` (kind table, column, measure, hierarchy,
                       role, perspective, calculation_item, expression) must be in the model; ``absent``
                       lists objects that must not be
    relationship       ``from`` and ``to`` as ``Table.Column``; optional ``cardinality`` (many_to_one,
                       one_to_one, one_to_many, many_to_many as seen from ``from``), ``cross_filter``
                       (single, both), ``active``; ``absent: true`` when it must not exist
    hidden             ``hidden`` and ``visible``: ``Table`` or ``Table.Column`` (or measure)
    measure            ``name`` (and ``table``) with optional ``contains`` / ``not_contains`` (text the
                       expression must or mustn't hold), ``format_string``, ``format_expression``
                       (true, or text it must hold), ``display_folder``, ``description`` (true)
    role               ``name`` with optional ``model_permission``, ``filters`` ({table: [text]}),
                       ``no_filter`` ([table]) and ``ols`` ({"Table" or "Table.Column": "none"})
    storage_mode       ``tables``: {table: import, directQuery, dual or directLake}
    refresh_policy     ``table`` with optional ``rolling_window_granularity``, ``rolling_window_periods``,
                       ``incremental_granularity``, ``incremental_periods``, ``detect_data_changes``
                       (true when it needs a polling expression) and ``mode`` (import or hybrid)
    calculation_group  ``table`` with optional ``items`` (names, in order when ``ordered``),
                       ``precedence``, ``item_contains`` ({item: [text]}) and ``format_items`` ([item]
                       with a format string expression)
    documented         ``objects``: ``Table`` or ``Table.Object`` each needs a description; optional
                       ``display_folders`` ({"Table.Object": folder})
    no_findings        ``rules``: the definition-only semantic model rules (model_practices: SM001,
                       SM002, SM003, SM004, SM005, SM007) must find nothing
    pbids              ``file`` (optional when there is one) with ``protocol``, ``address`` ({key:
                       value}) and optional ``mode``: version 0.1 and exactly one connection
    hierarchy          ``table`` and ``name`` with ``levels``: the columns of its levels, in order
    perspective        ``name`` with ``includes`` (and optional ``excludes``): ``Table`` or ``Table.Object``
                       that must (or mustn't) be in it
    synonyms           ``terms``: {"Table" or "Table.Column": [terms]} that the culture's linguistic
                       metadata (cultures/*.tmdl) must list for it; optional ``culture`` (en-US)
    field_parameter    ``table`` with ``fields``: the ``Table.Field`` refs its NAMEOF rows name, in order,
                       and a column carrying ParameterMetadata
    aggregation        ``table`` with ``columns``: {column: {base: "Table.Column", summarization: sum,
                       count, min, max or groupBy}} as its columns' alternateOf
    pbip_opens         every ``.pbip`` artifact names a folder in the project, every report's
                       ``definition.pbir`` points at a semantic model folder that is there, and every
                       ``.SemanticModel`` folder has a ``definition.pbism`` with a version and a definition

A pass is LOCAL VERIFIED: the definition was read the way the semantic model tools read it on this PC. It
checks the definition, not query results: no DAX ran, no data loaded and no Power BI engine was used.

Grading material: ``grading/<id>/solution.tmdl`` (a change set) must pass and at least two
``wrong-*.tmdl`` must fail.
"""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

from .. import model_practices, tmdl

ADAPTER = "model_lab"
CHECKS = ("definition_reads", "objects_present", "relationship", "hidden", "measure", "role", "storage_mode",
          "refresh_policy", "calculation_group", "documented", "no_findings", "pbids", "pbip_opens",
          "hierarchy", "perspective", "synonyms", "field_parameter", "aggregation")
SOLUTION_FILE = "solution.tmdl"
WRONG_GLOB = "wrong-*.tmdl"
MAX_BYTES = 2 * 1024 * 1024        # a change set is a few KB
MAX_PROJECT_BYTES = 5 * 1024 * 1024
MAX_FILES = 500
MAX_DEPTH = 8                      # folders in a path
MAX_JSON_BYTES = 1024 * 1024
RULES = ("SM001", "SM002", "SM003", "SM004", "SM005", "SM007")   # need only the definition
KINDS = ("table", "column", "measure", "hierarchy", "role", "perspective", "calculation_item", "expression")
MODES = ("import", "directQuery", "dual", "directLake")
SUMMARIZATIONS = ("groupBy", "sum", "count", "min", "max")
MAX_TERMS = 50
# NAMEOF('Table'[Column]) or NAMEOF(Table[Column]) in a field parameter's table. An unquoted name neither starts nor
# ends with a space, so the white space around it can't be split between the two (linear on runs of spaces).
_NAMEOF = re.compile(r"NAMEOF\s*\(\s*('(?:[^']|'')*'|[A-Za-z0-9_](?:[A-Za-z0-9_ ]{0,118}[A-Za-z0-9_])?)\s*\[([^\]\n]{1,120})\]\s*\)", re.IGNORECASE)
CARDINALITIES = ("many_to_one", "one_to_one", "one_to_many", "many_to_many")
_EXTENSIONS = (".tmdl", ".pbism", ".pbir", ".pbip", ".pbids", ".json")
_MARKER = re.compile(r"//[ \t]*(file|delete)[ \t]*:(.*)", re.IGNORECASE)   # the path is stripped in code: linear
_SEGMENT = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9 _.()&+,'-]{0,119}$")
_WINDOWS_DEVICES = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(10)), *(f"lpt{i}" for i in range(10))}
_SPACE = re.compile(r"\s+")
# One linear pass over learner text: quoted names, double-quoted strings, other runs, a lone quote.
_TOKEN = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|[^'\"]+|['\"]")


class Refused(ValueError):
    """A change set or project this lab won't read; the message says why, in words for the learner."""


def _no(kind: str, detail: str) -> dict[str, Any]:
    return {"kind": kind, "passed": False, "detail": detail}


def _ok(kind: str, detail: str) -> dict[str, Any]:
    return {"kind": kind, "passed": True, "detail": detail}


def _fold(name: Any) -> str:
    return str(name or "").casefold()


def _squash(text: Any) -> str:
    """Text compared without regard to case, white space or the quotes around a table name before a column or
    measure reference ('Store'[Region] and Store[Region] are the same in DAX), as an expression may be laid out."""
    tokens = _TOKEN.findall(str(text or ""))
    out = []
    for n, tok in enumerate(tokens):
        after = tokens[n + 1].lstrip() if n + 1 < len(tokens) else ""
        if len(tok) > 1 and tok[0] == tok[-1] == "'" and after.startswith("["):
            tok = tok[1:-1].replace("''", "'")   # 'Store'[Region]: the table's quotes are optional in DAX
        out.append(tok)
    return _SPACE.sub("", "".join(out)).casefold()


def project_path(rel: str) -> str:
    """``rel`` as a file path in the project, or Refused."""
    text = str(rel).strip().replace("\\", "/")
    parts = PurePosixPath(text).parts
    name = parts[-1] if parts else ""
    ok = (parts and not text.startswith("/") and len(parts) <= MAX_DEPTH + 1
          and all((_SEGMENT.fullmatch(p) or p == ".platform") and p.split(".")[0].casefold() not in _WINDOWS_DEVICES
                  and not p.endswith((".", " ")) for p in parts)
          and (name.casefold().endswith(_EXTENSIONS) or name == ".platform"))
    if not ok:
        raise Refused(f"{rel!r} isn't a file path in the project, such as definition/tables/Sales.tmdl.")
    return "/".join(parts)


def parse(text: str) -> dict[str, str | None]:
    """The change set as ``{path: new text, or None to delete}``, in order. Raises Refused, naming the
    line, for anything it can't read."""
    raw = str(text)
    if len(raw.encode("utf-8")) > MAX_BYTES:
        raise Refused(f"The change set is over {MAX_BYTES // (1024 * 1024)} MB; a change set is much smaller.")
    out: dict[str, str | None] = {}
    current: str | None = None
    body: list[str] = []

    def close() -> None:
        if current is not None:
            out[current] = "\n".join(body).strip("\n") + "\n"

    for n, line in enumerate(raw.lstrip("﻿").replace("\r\n", "\n").split("\n"), 1):
        m = _MARKER.fullmatch(line) if line.startswith("//") else None
        if not m:
            if current is None and line.strip() and not line.strip().startswith("//"):
                raise Refused(f"Line {n}: start each file with a line like // file: definition/tables/Sales.tmdl.")
            body.append(line)
            continue
        close()
        try:
            path = project_path(m.group(2).strip(" \t"))
        except Refused as exc:
            raise Refused(f"Line {n}: {exc}") from None
        if path in out or path == current:
            raise Refused(f"Line {n}: {path} is in the change set twice.")
        if m.group(1).lower() == "delete":
            out[path] = None
            current, body = None, []
        else:
            current, body = path, []
    close()
    return out


def apply(project: dict[str, str], changes: dict[str, str | None]) -> dict[str, str]:
    """The project's files after the change set."""
    files = dict(project)
    for path, text in changes.items():
        if text is None:
            files.pop(path, None)
        else:
            files[path] = text
    if len(files) > MAX_FILES:
        raise Refused(f"The project has more than {MAX_FILES} files.")
    if sum(len(t.encode("utf-8")) for t in files.values()) > MAX_PROJECT_BYTES:
        raise Refused(f"The project is over {MAX_PROJECT_BYTES // (1024 * 1024)} MB; an exercise's model is much smaller.")
    return files


# ---- reading the project

def _definition_folder(path: str) -> str | None:
    """The definition folder a .tmdl file sits in (``definition`` or ``X.SemanticModel/definition``)."""
    parts = path.split("/")
    for i, p in enumerate(parts[:-1]):
        if p == "definition":
            return "/".join(parts[:i + 1])
    return None


def _json(path: str, text: str) -> tuple[Any, str | None]:
    if len(text.encode("utf-8")) > MAX_JSON_BYTES:
        return None, f"{path} is over 1 MB, so it wasn't read."
    try:
        value = json.loads(text.lstrip("﻿"))
    except RecursionError:   # nested past the parser's stack: too_deep below never sees it
        return None, f"{path} nests too deeply to be read."
    except ValueError as exc:
        return None, f"{path} isn't valid JSON: {str(exc).split(chr(10))[0]}."
    if tmdl.too_deep(value):
        return None, f"{path} nests too deeply to be read."
    return value, None


def read(files: dict[str, str]) -> dict[str, Any]:
    """The project read: ``model`` (the TMSL model object, or None), ``json`` ({path: value}) and every
    ``problem`` in words."""
    problems: list[str] = []
    parsed: dict[str, Any] = {}
    for path in sorted(files):
        if not path.endswith(".tmdl"):
            value, why = _json(path, files[path])
            if why:
                problems.append(why)
            else:
                parsed[path] = value
    tmdl_files = {p: t for p, t in files.items() if p.endswith(".tmdl")}
    folders = {_definition_folder(p) for p in tmdl_files}
    model: dict[str, Any] | None = None
    if None in folders:
        problems.append(f"{next(p for p in sorted(tmdl_files) if _definition_folder(p) is None)} isn't in a "
                        "definition folder; TMDL files go under definition/.")
    elif len(folders) > 1:
        problems.append(f"The TMDL is in {len(folders)} definition folders ({', '.join(sorted(f for f in folders if f))}); "
                        "an exercise checks one semantic model.")
    elif tmdl_files:
        base = next(iter(folders)) or ""
        rel = {p[len(base) - len("definition"):]: t for p, t in tmdl_files.items()}
        try:
            bim, report = tmdl.to_bim(rel)
        except ValueError as exc:
            problems.append(str(exc))
        else:
            if tmdl.too_deep(bim):
                problems.append("The model nests too deeply to be read.")
            else:
                model = _dict(bim.get("model"))
                for row in report[:20]:
                    where = f" ({base}/{row['file'][len('definition/'):]})" if row.get("file", "").startswith("definition/") else ""
                    problems.append(f"{row.get('object', '')}: {row.get('message', 'not understood')}{where}".strip())
                if len(report) > 20:
                    problems.append(f"{len(report) - 20} more lines weren't understood.")
                if not [t for t in model.get("tables") or [] if isinstance(t, dict)]:
                    problems.append("The model has no tables.")
    return {"model": model, "json": parsed, "problems": problems}


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _tables(model: dict[str, Any] | None) -> list[dict[str, Any]]:
    return [t for t in (model or {}).get("tables") or [] if isinstance(t, dict)]


def _table(model: dict[str, Any] | None, name: Any) -> dict[str, Any] | None:
    return next((t for t in _tables(model) if _fold(t.get("name")) == _fold(name)), None)


def _items(obj: dict[str, Any] | None, key: str) -> list[dict[str, Any]]:
    return [x for x in (obj or {}).get(key) or [] if isinstance(x, dict)]


def _named(items: list[dict[str, Any]], name: Any) -> dict[str, Any] | None:
    return next((x for x in items if _fold(x.get("name")) == _fold(name)), None)


def split_ref(ref: str) -> tuple[str, str | None]:
    """``Table.Object`` as (table, object); ``Table`` alone as (table, None). Quotes may wrap either part
    ('Sales Order'.Amount) and a table name may itself hold a dot when quoted."""
    text = str(ref).strip()
    if text.startswith("'"):
        end = text.find("'", 1)
        while end != -1 and text[end + 1:end + 2] == "'":
            end = text.find("'", end + 2)
        if end == -1:
            return text, None
        table, rest = text[1:end].replace("''", "'"), text[end + 1:]
        return table, (rest[1:].strip("'") or None) if rest.startswith(".") else None
    table, _, obj = text.partition(".")
    return table, (obj.strip("'") or None) if obj else None


def _member(model: dict[str, Any] | None, ref: str) -> tuple[str, dict[str, Any] | None]:
    """The table, column, measure or hierarchy ``ref`` names, as (what it is, the object or None)."""
    table_name, obj_name = split_ref(ref)
    table = _table(model, table_name)
    if obj_name is None or table is None:
        return "table", table
    for kind, key in (("column", "columns"), ("measure", "measures"), ("hierarchy", "hierarchies")):
        found = _named(_items(table, key), obj_name)
        if found is not None:
            return kind, found
    return "object", None


def _find(model: dict[str, Any] | None, o: dict[str, Any]) -> bool:
    kind, name, table = o.get("kind"), o.get("name"), o.get("table")
    if kind == "table":
        return _table(model, name) is not None
    if kind in ("role", "perspective", "expression"):
        return _named(_items(model, f"{kind}s"), name) is not None
    if kind == "calculation_item":
        t = _table(model, table)
        return _named(_items((t or {}).get("calculationGroup") or {}, "calculationItems"), name) is not None
    key = {"column": "columns", "measure": "measures", "hierarchy": "hierarchies"}[str(kind)]
    tables = [_table(model, table)] if table else _tables(model)
    return any(_named(_items(t, key), name) is not None for t in tables if t)


def _label(o: dict[str, Any]) -> str:
    kind = str(o.get("kind", "")).replace("_", " ")
    return f"{kind} {o['table']}[{o['name']}]" if o.get("table") else f"{kind} {o.get('name')}"


def _relationships(model: dict[str, Any] | None) -> list[dict[str, Any]]:
    return _items(model, "relationships")


def _cardinality(r: dict[str, Any], reversed_: bool) -> str:
    a = str(r.get("fromCardinality") or "many").lower()
    b = str(r.get("toCardinality") or "one").lower()
    if reversed_:
        a, b = b, a
    return f"{a}_to_{b}"


def _mode(model: dict[str, Any], table: dict[str, Any]) -> str:
    """A table's storage mode: its partitions' mode, else the model's default (import)."""
    modes = {str(p.get("mode") or "") for p in _items(table, "partitions")} - {""}
    if len(modes) == 1:
        return modes.pop()
    if len(modes) > 1:
        return "mixed (" + ", ".join(sorted(modes)) + ")"
    return str(model.get("defaultMode") or "import")


def _expression(value: Any) -> str:
    return "\n".join(map(str, value)) if isinstance(value, list) else str(value or "")


def practices_item(model: dict[str, Any]) -> dict[str, Any]:
    """The model as model_practices.check reads one. Every table counts as a dimension: the definition
    doesn't say which tables are facts, so SM006 isn't offered here."""
    tables: list[dict[str, Any]] = []
    for t in _tables(model):
        cols: list[dict[str, Any]] = [{"name": str(c.get("name") or ""), "type": c.get("dataType") or None, "hidden": bool(c.get("isHidden")),
                 "description": _expression(c.get("description"))}
                for c in _items(t, "columns") if c.get("type") != "rowNumber"]
        tables.append({"name": str(t.get("name") or ""), "entity": None, "dimension": True,
                       "description": _expression(t.get("description")), "columns": cols})
    by_name = {_fold(t["name"]): t for t in tables}

    def col_type(table: Any, column: Any) -> str | None:
        t = by_name.get(_fold(table))
        return next((c["type"] for c in (t or {}).get("columns", []) if _fold(c["name"]) == _fold(column)), None)

    rels = [{"from_table": str(r.get("fromTable") or ""), "from_column": str(r.get("fromColumn") or ""),
             "to_table": str(r.get("toTable") or ""), "to_column": str(r.get("toColumn") or ""),
             "from_type": col_type(r.get("fromTable"), r.get("fromColumn")),
             "to_type": col_type(r.get("toTable"), r.get("toColumn")), "active": r.get("isActive", True) is not False}
            for r in _relationships(model) if r.get("fromTable") and r.get("toTable")]
    # model_practices matches names exactly; give each relationship the table's own spelling
    for r in rels:
        for side in ("from_table", "to_table"):
            if _fold(r[side]) in by_name:
                r[side] = by_name[_fold(r[side])]["name"]
    return {"kind": "model", "id": "", "tables": tables, "relationships": rels}


# ---- checks

def _strings(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(x, str) and x.strip() for x in value)


def _string_map(value: Any, lists: bool = False) -> bool:
    return (isinstance(value, dict) and bool(value) and all(isinstance(k, str) and k.strip() for k in value)
            and all(_strings(v) if lists else isinstance(v, str) and v.strip() for v in value.values()))


def check_problems(c: dict[str, Any]) -> list[str]:
    kind = c.get("kind")
    out: list[str] = []
    if kind == "objects_present":
        objs = list(c.get("objects") or []) + list(c.get("absent") or [])
        if not objs or not all(isinstance(x, list) for x in (c.get("objects") or [], c.get("absent") or [])):
            return ["check objects_present needs objects (or absent)"]
        for n, o in enumerate(objs, 1):
            if not isinstance(o, dict) or o.get("kind") not in KINDS or not isinstance(o.get("name"), str) or not o["name"]:
                out.append(f"check objects_present object {n} needs kind ({', '.join(KINDS)}) and name")
            elif o["kind"] == "calculation_item" and not o.get("table"):
                out.append(f"check objects_present object {n}: a calculation_item names its table")
    elif kind == "relationship":
        if not all(isinstance(c.get(k), str) and split_ref(c[k])[1] for k in ("from", "to")):
            out.append("check relationship needs from and to as Table.Column")
        if "cardinality" in c and c["cardinality"] not in CARDINALITIES:
            out.append(f"check relationship: cardinality is one of {', '.join(CARDINALITIES)}")
        if "cross_filter" in c and c["cross_filter"] not in ("single", "both"):
            out.append("check relationship: cross_filter is single or both")
        for k in ("active", "absent"):
            if k in c and not isinstance(c[k], bool):
                out.append(f"check relationship: {k} is true or false")
    elif kind == "hidden":
        if not (c.get("hidden") or c.get("visible")) or not all(_strings(c[k]) for k in ("hidden", "visible") if k in c):
            out.append("check hidden needs hidden or visible, each a list of Table or Table.Column")
    elif kind == "measure":
        if not isinstance(c.get("name"), str) or not c["name"].strip():
            out.append("check measure needs name")
        out += [f"check measure: {k} is a list of text" for k in ("contains", "not_contains") if k in c and not _strings(c[k])]
        out += [f"check measure: {k} is text" for k in ("format_string", "display_folder", "table")
                if k in c and not (isinstance(c[k], str) and c[k].strip())]
        if "format_expression" in c and not (c["format_expression"] is True or _strings(c["format_expression"])):
            out.append("check measure: format_expression is true or a list of text")
        if "description" in c and c["description"] is not True:
            out.append("check measure: description is true")
    elif kind == "role":
        if not isinstance(c.get("name"), str) or not c["name"].strip():
            out.append("check role needs name")
        if "filters" in c and not _string_map(c["filters"], lists=True):
            out.append("check role: filters maps a table to the text its filter must hold")
        if "no_filter" in c and not _strings(c["no_filter"]):
            out.append("check role: no_filter is a list of tables")
        if "ols" in c and not (_string_map(c["ols"]) and all(v in ("none", "read") for v in c["ols"].values())):
            out.append("check role: ols maps Table or Table.Column to none or read")
        if "model_permission" in c and c["model_permission"] not in ("read", "readRefresh", "refresh", "administrator", "none"):
            out.append("check role: model_permission is read, readRefresh, refresh, administrator or none")
    elif kind == "storage_mode":
        if not _string_map(c.get("tables")) or not all(v in MODES for v in c["tables"].values()):
            out.append(f"check storage_mode needs tables, each {', '.join(MODES)}")
    elif kind == "refresh_policy":
        if not isinstance(c.get("table"), str) or not c["table"].strip():
            out.append("check refresh_policy needs table")
        if "mode" in c and c["mode"] not in ("import", "hybrid"):
            out.append("check refresh_policy: mode is import or hybrid")
        if "detect_data_changes" in c and not isinstance(c["detect_data_changes"], bool):
            out.append("check refresh_policy: detect_data_changes is true or false")
    elif kind == "calculation_group":
        if not isinstance(c.get("table"), str) or not c["table"].strip():
            out.append("check calculation_group needs table")
        out += [f"check calculation_group: {k} is a list of names" for k in ("items", "format_items") if k in c and not _strings(c[k])]
        if "item_contains" in c and not _string_map(c["item_contains"], lists=True):
            out.append("check calculation_group: item_contains maps an item to the text it must hold")
        if "precedence" in c and (isinstance(c["precedence"], bool) or not isinstance(c["precedence"], int)):
            out.append("check calculation_group: precedence is a whole number")
    elif kind == "documented":
        if not _strings(c.get("objects")) and not _string_map(c.get("display_folders")):
            out.append("check documented needs objects or display_folders")
        if "objects" in c and not _strings(c["objects"]):
            out.append("check documented: objects is a list of Table or Table.Object")
        if "display_folders" in c and not _string_map(c["display_folders"]):
            out.append("check documented: display_folders maps Table.Object to a folder")
    elif kind == "no_findings":
        if not _strings(c.get("rules")) or [r for r in c["rules"] if r not in RULES]:
            out.append(f"check no_findings needs rules, from {', '.join(RULES)}")
    elif kind == "hierarchy":
        if not all(isinstance(c.get(k), str) and c[k].strip() for k in ("table", "name")) or not _strings(c.get("levels")):
            out.append("check hierarchy needs table, name and levels (its columns, in order)")
    elif kind == "perspective":
        if not isinstance(c.get("name"), str) or not c["name"].strip() or not _strings(c.get("includes")):
            out.append("check perspective needs name and includes (Table or Table.Object)")
        if "excludes" in c and not _strings(c["excludes"]):
            out.append("check perspective: excludes is a list of Table or Table.Object")
    elif kind == "synonyms":
        terms = c.get("terms")
        if not _string_map(terms, lists=True) or sum(len(v) for v in _dict(terms).values()) > MAX_TERMS:
            out.append(f"check synonyms needs terms: {{\"Table\" or \"Table.Column\": [terms]}}, at most {MAX_TERMS}")
        if "culture" in c and not (isinstance(c["culture"], str) and c["culture"].strip()):
            out.append("check synonyms: culture is a name such as en-US")
    elif kind == "field_parameter":
        if not isinstance(c.get("table"), str) or not c["table"].strip() or not _strings(c.get("fields")) \
                or not all(split_ref(f)[1] for f in c["fields"]):
            out.append("check field_parameter needs table and fields (Table.Field, in order)")
    elif kind == "aggregation":
        cols = c.get("columns")
        if not isinstance(c.get("table"), str) or not c["table"].strip() or not isinstance(cols, dict) or not cols \
                or not all(isinstance(v, dict) and isinstance(v.get("base"), str) and split_ref(v["base"])[1]
                           and v.get("summarization") in SUMMARIZATIONS for v in cols.values()):
            out.append(f"check aggregation needs table and columns: {{column: {{base: Table.Column, summarization: "
                       f"{', '.join(SUMMARIZATIONS)}}}}}")
    elif kind == "pbids":
        if not isinstance(c.get("protocol"), str) or not c["protocol"].strip() or not _string_map(c.get("address")):
            out.append("check pbids needs protocol and address")
        if "file" in c:
            try:
                project_path(c["file"])
            except Refused:
                out.append("check pbids: file is a .pbids path in the project")
    return out


def spec_problems(eid: str, ex: dict[str, Any]) -> list[str]:
    project = ex.get("definition")
    if not isinstance(project, dict) or not project:
        return [f"{eid}: a model_lab exercise needs definition, its files by path in the project"]
    names = set(ex.get("files") or [])
    out = []
    for rel, source in project.items():
        try:
            project_path(rel)
        except Refused as exc:
            out.append(f"{eid}: definition {exc}")
        if source not in names:
            out.append(f"{eid}: definition takes {source!r}, which isn't listed in files")
    if not str(ex.get("starter") or "").endswith(".tmdl"):
        out.append(f"{eid}: a model_lab exercise starts from a change set (starter: changes.tmdl)")
    return out


def load_project(exercise_folder: Path, ex: dict[str, Any]) -> dict[str, str]:
    return {project_path(rel): (exercise_folder / str(src)).read_text(encoding="utf-8")
            for rel, src in (ex.get("definition") or {}).items()}


def _check(c: dict[str, Any], got: dict[str, Any], files: dict[str, str]) -> dict[str, Any]:
    kind = str(c["kind"])
    model, problems = got["model"], got["problems"]
    if kind == "definition_reads":
        if problems:
            more = f" ({len(problems) - 1} more)" if len(problems) > 1 else ""
            return _no(kind, problems[0] + more)
        n = sum(1 for p in files if p.endswith(".tmdl"))
        return _ok(kind, f"All {len(files)} files read{f', {n} of them TMDL' if n else ''}, with nothing left out.")
    if kind in ("pbids", "pbip_opens"):
        return (_pbids if kind == "pbids" else _pbip)(c, got, files)
    if model is None:
        return _no(kind, problems[0] if problems else "The project has no semantic model definition to read.")
    if kind == "objects_present":
        for o in c.get("objects") or []:
            if not _find(model, o):
                return _no(kind, f"The model has no {_label(o)}.")
        for o in c.get("absent") or []:
            if _find(model, o):
                return _no(kind, f"The model still has {_label(o)}.")
        n = len(c.get("objects") or []) + len(c.get("absent") or [])
        return _ok(kind, f"All {n} objects are as expected.")
    if kind == "relationship":
        return _relationship(c, model)
    if kind == "hidden":
        for ref, want in [(r, True) for r in c.get("hidden") or []] + [(r, False) for r in c.get("visible") or []]:
            what, obj = _member(model, ref)
            if obj is None:
                return _no(kind, f"The model has no {ref}.")
            if bool(obj.get("isHidden")) != want:
                return _no(kind, f"{ref} is {'visible' if want else 'hidden'}; it should be {'hidden' if want else 'visible'}.")
        return _ok(kind, "Every listed object is hidden or visible as it should be.")
    if kind == "measure":
        return _measure(c, model)
    if kind == "role":
        return _role(c, model)
    if kind == "storage_mode":
        for name, want in c["tables"].items():
            t = _table(model, name)
            if t is None:
                return _no(kind, f"The model has no table {name}.")
            mode = _mode(model, t)
            if mode.casefold() != want.casefold():
                return _no(kind, f"{name} is {mode}; it should be {want}.")
        return _ok(kind, f"All {len(c['tables'])} tables have the storage mode they should.")
    if kind == "refresh_policy":
        return _refresh(c, model)
    if kind == "calculation_group":
        return _calc_group(c, model)
    if kind == "documented":
        for ref in c.get("objects") or []:
            _, obj = _member(model, ref)
            if obj is None:
                return _no(kind, f"The model has no {ref}.")
            if not _expression(obj.get("description")).strip():
                return _no(kind, f"{ref} has no description.")
        for ref, folder in (c.get("display_folders") or {}).items():
            _, obj = _member(model, ref)
            if obj is None:
                return _no(kind, f"The model has no {ref}.")
            have = str(obj.get("displayFolder") or "")
            if have.replace("/", "\\").casefold() != folder.replace("/", "\\").casefold():
                return _no(kind, f"{ref} is in display folder {have!r}; it should be in {folder!r}." if have
                           else f"{ref} isn't in a display folder; it should be in {folder!r}.")
        return _ok(kind, "Every listed object is documented as it should be.")
    if kind in _MODEL_CHECKS:
        return _MODEL_CHECKS[kind](c, model)
    if kind == "no_findings":
        settings = {r.id: {"enabled": r.id in c["rules"]} for r in model_practices.RULES}
        found = model_practices.check(practices_item(model), settings)["findings"]
        if found:
            f = found[0]
            more = f" ({len(found) - 1} more)" if len(found) > 1 else ""
            return _no(kind, f"{f['rule_id']} {f['rule']}: {f['object']}{more}.")
        return _ok(kind, f"Rules {', '.join(c['rules'])} find nothing.")
    return _no(kind, f"A model definition exercise can't check {kind}.")


def _ref_same(a: Any, b: str) -> bool:
    """Two ``Table.Column`` refs name the same column (quotes, case and spaces around the dot aside)."""
    ta, ca = split_ref(str(a))
    tb, cb = split_ref(b)
    return _fold(ta.strip()) == _fold(tb.strip()) and _fold((ca or "").strip()) == _fold((cb or "").strip())


def _ordinal(level: dict[str, Any]) -> int:
    n = level.get("ordinal")
    return n if isinstance(n, int) and not isinstance(n, bool) else 0


def _ref_key(ref: str) -> tuple[str, str]:
    table, col = split_ref(ref)
    return _fold(table.strip()), _fold((col or "").strip())


def _hierarchy(c: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    kind = "hierarchy"
    t = _table(model, c["table"])
    h = _named(_items(t, "hierarchies"), c["name"]) if t else None
    if h is None:
        return _no(kind, f"The model has no hierarchy {c['table']}[{c['name']}].")
    levels = sorted(_items(h, "levels"), key=_ordinal)
    have = [str(lv.get("column") or "") for lv in levels]
    want = list(c["levels"])
    if [_fold(x) for x in have] != [_fold(x) for x in want]:
        if sorted(map(_fold, have)) == sorted(map(_fold, want)):
            return _no(kind, f"{c['name']}'s levels are in the wrong order: {' > '.join(have)}.")
        return _no(kind, f"{c['name']} has levels {' > '.join(have) or 'none'}; it needs {len(want)} levels over other columns.")
    return _ok(kind, f"{c['name']} has its {len(want)} levels in order.")


def _perspective(c: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    kind = "perspective"
    p = _named(_items(model, "perspectives"), c["name"])
    if p is None:
        return _no(kind, f"The model has no perspective {c['name']}.")

    def holds(ref: str) -> bool:
        table_name, obj = split_ref(ref)
        pt = _named(_items(p, "tables"), table_name)
        if pt is None:
            return False
        if obj is None:
            return True
        return any(_named(_items(pt, key), obj) is not None for key in ("columns", "measures", "hierarchies"))

    for ref in c["includes"]:
        if not holds(ref):
            return _no(kind, f"Perspective {c['name']} doesn't include {ref}.")
    for ref in c.get("excludes") or []:
        if holds(ref):
            return _no(kind, f"Perspective {c['name']} still includes {ref}.")
    return _ok(kind, f"Perspective {c['name']} shows what it should.")


def _culture_entities(model: dict[str, Any], culture: str | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for cu in _items(model, "cultures"):
        if culture and _fold(cu.get("name")) != _fold(culture):
            continue
        content = _dict(_dict(cu.get("linguisticMetadata")).get("content"))
        out += [e for e in _dict(content.get("Entities")).values() if isinstance(e, dict)]
    return out


def _terms(entity: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    for t in entity.get("Terms") or []:
        if isinstance(t, dict):
            out |= {_fold(k) for k in t}
        elif isinstance(t, str):
            out.add(_fold(t))
    return out


def _synonyms(c: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    kind = "synonyms"
    culture = c.get("culture")
    entities = _culture_entities(model, culture)
    if not entities:
        return _no(kind, f"The model has no linguistic metadata{f' for {culture}' if culture else ''} (cultures/*.tmdl).")
    for ref, words in c["terms"].items():
        table_name, col = split_ref(ref)
        bound = [e for e in entities
                 if _fold(_dict(_dict(e.get("Definition")).get("Binding")).get("ConceptualEntity")) == _fold(table_name)
                 and _fold(_dict(_dict(e.get("Definition")).get("Binding")).get("ConceptualProperty")) == _fold(col)]
        have = set().union(*(_terms(e) for e in bound)) if bound else set()
        missing = [w for w in words if _fold(w) not in have]
        if missing:
            return _no(kind, f"{ref} has no synonym {missing[0]!r}" + (f" ({len(missing) - 1} more missing)." if len(missing) > 1 else "."))
    return _ok(kind, f"Every listed synonym is there for {len(c['terms'])} objects.")


def _field_parameter(c: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    kind = "field_parameter"
    t = _table(model, c["table"])
    if t is None:
        return _no(kind, f"The model has no table {c['table']}.")
    source = "\n".join(_expression(_dict(p.get("source")).get("expression")) for p in _items(t, "partitions"))
    have = [(_fold(tmdl.unquote(m.group(1).strip()).strip()), _fold(m.group(2).strip())) for m in _NAMEOF.finditer(source)]
    if not have:
        return _no(kind, f"{c['table']} has no NAMEOF rows, so it isn't a field parameter.")
    if not any(_named(_items(col, "extendedProperties"), "ParameterMetadata") for col in _items(t, "columns")):
        return _no(kind, f"{c['table']} has no column with ParameterMetadata, so Power BI won't treat it as a field parameter.")
    want = [_ref_key(w) for w in c["fields"]]
    if have != want:
        if sorted(have) == sorted(want):
            return _no(kind, f"{c['table']}'s fields are in another order than asked.")
        return _no(kind, f"{c['table']} names {len(have)} fields; it should name {len(want)}, not the same set.")
    return _ok(kind, f"{c['table']} names its {len(want)} fields in order.")


def _aggregation(c: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    kind = "aggregation"
    t = _table(model, c["table"])
    if t is None:
        return _no(kind, f"The model has no table {c['table']}.")
    for name, want in c["columns"].items():
        col = _named(_items(t, "columns"), name)
        if col is None:
            return _no(kind, f"{c['table']} has no column {name}.")
        alt = _dict(col.get("alternateOf"))
        if not alt:
            return _no(kind, f"{c['table']}[{name}] isn't an aggregation of another column (no alternateOf).")
        base = alt.get("baseColumn")
        if isinstance(base, str) and "." not in base and alt.get("baseTable"):
            base = f"{alt['baseTable']}.{base}"
        if not _ref_same(base, want["base"]):
            return _no(kind, f"{c['table']}[{name}] stands for {base or 'no column'}; it should stand for {want['base']}.")
        if str(alt.get("summarization") or "").casefold() != want["summarization"].casefold():
            return _no(kind, f"{c['table']}[{name}] summarizes by {alt.get('summarization') or 'nothing'}; "
                             f"it should be {want['summarization']}.")
    return _ok(kind, f"{c['table']}'s {len(c['columns'])} aggregation columns map as they should.")


def _relationship(c: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    kind = "relationship"
    (ft, fc), (tt, tc) = split_ref(c["from"]), split_ref(c["to"])
    match, reversed_ = None, False
    for r in _relationships(model):
        ends = (_fold(r.get("fromTable")), _fold(r.get("fromColumn")), _fold(r.get("toTable")), _fold(r.get("toColumn")))
        if ends == (_fold(ft), _fold(fc), _fold(tt), _fold(tc)):
            match = r
            break
        if ends == (_fold(tt), _fold(tc), _fold(ft), _fold(fc)):
            match, reversed_ = r, True
    label = f"{c['from']} to {c['to']}"
    if c.get("absent"):
        return _no(kind, f"The model still relates {label}.") if match else _ok(kind, f"The model doesn't relate {label}.")
    if match is None:
        return _no(kind, f"The model has no relationship from {label}.")
    if "cardinality" in c and _cardinality(match, reversed_) != c["cardinality"]:
        have = _cardinality(match, reversed_).replace("_", " ")
        return _no(kind, f"The relationship from {label} is {have}; it should be {c['cardinality'].replace('_', ' ')}.")
    if "cross_filter" in c:
        both = str(match.get("crossFilteringBehavior") or "oneDirection").casefold() == "bothdirections"
        if both != (c["cross_filter"] == "both"):
            return _no(kind, f"The relationship from {label} filters in {'both directions' if both else 'one direction'}; "
                             f"it should filter in {'both directions' if c['cross_filter'] == 'both' else 'one direction'}.")
    if "active" in c:
        active = match.get("isActive", True) is not False
        if active != c["active"]:
            return _no(kind, f"The relationship from {label} is {'active' if active else 'inactive'}; it should be "
                             f"{'active' if c['active'] else 'inactive'}.")
    return _ok(kind, f"The relationship from {label} is as it should be.")


def _measure(c: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    kind = "measure"
    tables = [_table(model, c["table"])] if c.get("table") else _tables(model)
    m = next((x for t in tables if t for x in [_named(_items(t, "measures"), c["name"])] if x), None)
    if m is None:
        return _no(kind, f"The model has no measure {c['name']}" + (f" in {c['table']}." if c.get("table") else "."))
    expr = _squash(_expression(m.get("expression")))
    for text in c.get("contains") or []:
        if _squash(text) not in expr:
            return _no(kind, f"{c['name']}'s expression doesn't use {text}.")
    for text in c.get("not_contains") or []:
        if _squash(text) in expr:
            return _no(kind, f"{c['name']}'s expression still uses {text}.")
    if "format_string" in c and str(m.get("formatString") or "") != c["format_string"]:
        have = m.get("formatString")
        return _no(kind, f"{c['name']}'s format string is {have!r}; it should be {c['format_string']!r}." if have
                   else f"{c['name']} has no format string; it should be {c['format_string']!r}.")
    if "format_expression" in c:
        fmt = _squash(_expression(((m.get("formatStringDefinition") or {}) if isinstance(m.get("formatStringDefinition"), dict)
                                   else {}).get("expression")))
        if not fmt:
            return _no(kind, f"{c['name']} has no format string expression.")
        for text in c["format_expression"] if isinstance(c["format_expression"], list) else []:
            if _squash(text) not in fmt:
                return _no(kind, f"{c['name']}'s format string expression doesn't use {text}.")
    if "display_folder" in c and str(m.get("displayFolder") or "").casefold() != c["display_folder"].casefold():
        return _no(kind, f"{c['name']} isn't in display folder {c['display_folder']!r}.")
    if c.get("description") and not _expression(m.get("description")).strip():
        return _no(kind, f"{c['name']} has no description.")
    return _ok(kind, f"{c['name']} is defined as it should be.")


def _role(c: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    kind = "role"
    role = _named(_items(model, "roles"), c["name"])
    if role is None:
        return _no(kind, f"The model has no role {c['name']}.")
    if "model_permission" in c and str(role.get("modelPermission") or "read").casefold() != c["model_permission"].casefold():
        return _no(kind, f"Role {c['name']}'s model permission is {role.get('modelPermission') or 'read'}; it should be "
                         f"{c['model_permission']}.")
    perms = _items(role, "tablePermissions")
    for table, texts in (c.get("filters") or {}).items():
        p = _named(perms, table)
        expr = _squash(_expression((p or {}).get("filterExpression")))
        if not expr:
            return _no(kind, f"Role {c['name']} doesn't filter {table}.")
        for text in texts:
            if _squash(text) not in expr:
                return _no(kind, f"Role {c['name']}'s filter on {table} doesn't use {text}.")
    for table in c.get("no_filter") or []:
        if _squash(_expression((_named(perms, table) or {}).get("filterExpression"))):
            return _no(kind, f"Role {c['name']} filters {table}; it shouldn't.")
    for ref, want in (c.get("ols") or {}).items():
        table, column = split_ref(ref)
        p = _named(perms, table)
        if column is None:
            have = str((p or {}).get("metadataPermission") or "read")
        else:
            have = str((_named(_items(p, "columnPermissions"), column) or {}).get("metadataPermission") or "read")
        if have.casefold() != want.casefold():
            return _no(kind, f"Role {c['name']} {'hides' if have == 'none' else 'can see'} {ref}; it should "
                             f"{'hide it' if want == 'none' else 'see it'}.")
    return _ok(kind, f"Role {c['name']} is defined as it should be.")


def _refresh(c: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    kind = "refresh_policy"
    t = _table(model, c["table"])
    if t is None:
        return _no(kind, f"The model has no table {c['table']}.")
    policy = t.get("refreshPolicy") if isinstance(t.get("refreshPolicy"), dict) else None
    if not policy:
        return _no(kind, f"{c['table']} has no refresh policy.")
    for key, prop in (("rolling_window_granularity", "rollingWindowGranularity"), ("rolling_window_periods", "rollingWindowPeriods"),
                      ("incremental_granularity", "incrementalGranularity"), ("incremental_periods", "incrementalPeriods")):
        if key in c and str(policy.get(prop, "")).casefold() != str(c[key]).casefold():
            return _no(kind, f"{c['table']}'s {key.replace('_', ' ')} is {policy.get(prop) or 'not set'}; it should be {c[key]}.")
    if "detect_data_changes" in c and bool(_expression(policy.get("pollingExpression")).strip()) != c["detect_data_changes"]:
        return _no(kind, f"{c['table']}'s policy {'detects' if not c['detect_data_changes'] else 'does not detect'} data changes; "
                         f"it should {'detect them' if c['detect_data_changes'] else 'not'}.")
    if "mode" in c:
        hybrid = str(policy.get("mode") or "import").casefold() == "hybrid"
        if hybrid != (c["mode"] == "hybrid"):
            return _no(kind, f"{c['table']}'s policy is {'hybrid' if hybrid else 'import'}; it should be {c['mode']}.")
    return _ok(kind, f"{c['table']}'s refresh policy is as it should be.")


def _calc_group(c: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    kind = "calculation_group"
    t = _table(model, c["table"])
    group = (t or {}).get("calculationGroup")
    if not isinstance(group, dict):
        return _no(kind, f"The model has no calculation group {c['table']}.")
    items = _items(group, "calculationItems")
    names = [str(i.get("name") or "") for i in items]
    if "items" in c:
        have = [_fold(x) for x in names]
        missing = [x for x in c["items"] if _fold(x) not in have]
        if missing:
            return _no(kind, f"{c['table']} has no item{'s' if len(missing) > 1 else ''} {', '.join(missing)}.")
        if c.get("ordered"):
            # Power BI orders items by ordinal when they have one, else as the definition lists them
            shown = [_fold(i.get("name")) for n, i in sorted(enumerate(items), key=lambda p: (
                p[1]["ordinal"] if isinstance(p[1].get("ordinal"), int) else 1_000_000, p[0]))]
            want = [_fold(x) for x in c["items"]]
            if [x for x in shown if x in want] != want:
                return _no(kind, f"{c['table']}'s items aren't in the order {', '.join(c['items'])}.")
    if "precedence" in c and group.get("precedence", 0) != c["precedence"]:
        return _no(kind, f"{c['table']}'s precedence is {group.get('precedence', 0)}; it should be {c['precedence']}.")
    for name, texts in (c.get("item_contains") or {}).items():
        item = _named(items, name)
        if item is None:
            return _no(kind, f"{c['table']} has no item {name}.")
        expr = _squash(_expression(item.get("expression")))
        for text in texts:
            if _squash(text) not in expr:
                return _no(kind, f"{c['table']}'s item {name} doesn't use {text}.")
    for name in c.get("format_items") or []:
        item = _named(items, name)
        fmt = (item or {}).get("formatStringDefinition")
        if not (isinstance(fmt, dict) and _expression(fmt.get("expression")).strip()):
            return _no(kind, f"{c['table']}'s item {name} has no format string expression.")
    return _ok(kind, f"Calculation group {c['table']} is defined as it should be.")


def _pbids(c: dict[str, Any], got: dict[str, Any], files: dict[str, str]) -> dict[str, Any]:
    kind = "pbids"
    names = [p for p in files if p.casefold().endswith(".pbids")]
    path = project_path(c["file"]) if c.get("file") else (names[0] if len(names) == 1 else None)
    if path is None:
        return _no(kind, "The project has no .pbids file." if not names else
                   f"The project has {len(names)} .pbids files; the exercise names the one it checks.")
    if path not in files:
        return _no(kind, f"The project has no {path}.")
    doc = got["json"].get(path)
    if not isinstance(doc, dict):
        why = next((p for p in got["problems"] if p.startswith(path)), f"{path} isn't a JSON object.")
        return _no(kind, why)
    if str(doc.get("version")) != "0.1":
        return _no(kind, f"{path} needs \"version\": \"0.1\".")
    conns = doc.get("connections")
    if not isinstance(conns, list) or len(conns) != 1 or not isinstance(conns[0], dict):
        return _no(kind, f"{path} needs exactly one connection; Power BI Desktop opens one data source per file.")
    details = _dict(conns[0].get("details"))
    if _fold(details.get("protocol")) != _fold(c["protocol"]):
        return _no(kind, f"{path} uses protocol {details.get('protocol')!r}; it should be {c['protocol']!r}.")
    address = _dict(details.get("address"))
    for key, want in c["address"].items():
        have = next((v for k, v in address.items() if _fold(k) == _fold(key)), None)
        if have is None:
            return _no(kind, f"{path}'s address has no {key}.")
        if _fold(str(have).strip()) != _fold(want.strip()):
            return _no(kind, f"{path}'s {key} is {have!r}; it should be {want!r}.")
    if "mode" in c and _fold(conns[0].get("mode")) != _fold(c["mode"]):
        return _no(kind, f"{path}'s mode is {conns[0].get('mode')!r}; it should be {c['mode']!r}.")
    return _ok(kind, f"{path} connects to the right source.")


def _pbip(c: dict[str, Any], got: dict[str, Any], files: dict[str, str]) -> dict[str, Any]:
    kind = "pbip_opens"
    folders = {"/".join(p.split("/")[:i]) for p in files for i in range(1, p.count("/") + 1)}
    pbips = [p for p in files if p.casefold().endswith(".pbip")]
    if not pbips:
        return _no(kind, "The project has no .pbip file.")
    for path in pbips:
        doc = got["json"].get(path)
        if not isinstance(doc, dict):
            return _no(kind, next((p for p in got["problems"] if p.startswith(path)), f"{path} isn't a JSON object."))
        arts = doc.get("artifacts")
        if not isinstance(arts, list) or not arts:
            return _no(kind, f"{path} lists no artifacts; it needs one like {{\"report\": {{\"path\": \"Sales.Report\"}}}}.")
        base = path.rsplit("/", 1)[0] + "/" if "/" in path else ""
        for a in arts:
            ref = next((v.get("path") for v in a.values() if isinstance(v, dict)), None) if isinstance(a, dict) else None
            if not isinstance(ref, str) or (base + ref.replace("\\", "/")).strip("/") not in folders:
                return _no(kind, f"{path} names {ref!r}, which isn't a folder in the project.")
    for path in [p for p in files if p.endswith("/definition.pbir")]:
        doc = got["json"].get(path)
        if not isinstance(doc, dict):
            return _no(kind, next((p for p in got["problems"] if p.startswith(path)), f"{path} isn't a JSON object."))
        ds = _dict(doc.get("datasetReference"))
        by_path = ds.get("byPath") if isinstance(ds.get("byPath"), dict) else None
        if by_path is None and isinstance(ds.get("byConnection"), dict):
            continue   # a thin report on a published model: nothing in the project to resolve
        target = str((by_path or {}).get("path") or "").replace("\\", "/")
        norm = _normalize(f"{path.rsplit('/', 1)[0]}/{target}") if target else None   # relative to the report folder
        if not target or norm is None or norm not in folders or not norm.endswith(".SemanticModel"):
            return _no(kind, f"{path} points at {target or 'no semantic model'!r}, which isn't a .SemanticModel folder in the project.")
    for folder in sorted(f for f in folders if f.endswith(".SemanticModel")):
        pbism = f"{folder}/definition.pbism"
        doc = got["json"].get(pbism)
        if not isinstance(doc, dict) or not doc.get("version"):
            return _no(kind, f"{folder} needs a definition.pbism with a version.")
        if not any(p.startswith(f"{folder}/definition/") and p.endswith(".tmdl") for p in files) and f"{folder}/model.bim" not in files:
            return _no(kind, f"{folder} has no definition: it needs definition/ with TMDL files.")
    if got["problems"]:
        return _no(kind, got["problems"][0])
    return _ok(kind, "Every artifact and reference in the project resolves, so Power BI Desktop can open it.")


def _normalize(path: str) -> str | None:
    """``a/b/../c`` as ``a/c``; None when it climbs out of the project."""
    out: list[str] = []
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not out:
                return None
            out.pop()
        else:
            out.append(part)
    return "/".join(out)


def grade(text: str, exercise_folder: Path, ex: dict[str, Any]) -> dict[str, Any]:
    """Every check of ``ex`` on the change set ``text``. A change set this lab can't read fails every
    check with the same plain reason."""
    project = load_project(exercise_folder, ex)
    try:
        files = apply(project, parse(text))
    except Refused as exc:
        return {"passed": False, "results": [_no(str(c["kind"]), str(exc)) for c in ex["validation"]]}
    got = read(files)
    results = [_check(c, got, files) for c in ex["validation"]]
    return {"passed": bool(results) and all(r["passed"] for r in results), "results": results}


def run(exercise_folder: Path, ex: dict[str, Any], text: str, limit: int = 200) -> dict[str, Any]:
    """What Run shows: the model as read after the change set, one row per object (tables with their
    storage mode, columns, measures, relationships, roles), then anything that couldn't be read. Nothing
    is checked here, and no expression runs."""
    files = apply(load_project(exercise_folder, ex), parse(text))
    got = read(files)
    model = got["model"] or {}
    rows: list[list[str]] = []
    for t in _tables(model):
        name = str(t.get("name") or "")
        group = " (calculation group)" if isinstance(t.get("calculationGroup"), dict) else ""
        rows.append(["table", name, f"{_mode(model, t)}{group}{', hidden' if t.get('isHidden') else ''}"])
        for c in _items(t, "columns"):
            rows.append(["column", f"{name}[{c.get('name')}]", f"{c.get('dataType') or ''}{', hidden' if c.get('isHidden') else ''}"])
        for m in _items(t, "measures"):
            rows.append(["measure", f"{name}[{m.get('name')}]", _expression(m.get("expression"))[:200]])
    for r in _relationships(model):
        state = ("" if r.get("isActive", True) is not False else ", inactive") + (
            ", both directions" if str(r.get("crossFilteringBehavior") or "").casefold() == "bothdirections" else "")
        rows.append(["relationship", f"{r.get('fromTable')}[{r.get('fromColumn')}] to {r.get('toTable')}[{r.get('toColumn')}]",
                     _cardinality(r, False).replace("_", " ") + state])
    for role in _items(model, "roles"):
        filtered = [str(p.get("name")) for p in _items(role, "tablePermissions") if _expression(p.get("filterExpression")).strip()]
        rows.append(["role", str(role.get("name") or ""), f"filters {', '.join(filtered)}" if filtered else "no row filters"])
    rows += [["problem", "", p] for p in got["problems"]]
    return {"columns": ["kind", "object", "detail"], "rows": rows[:limit], "more": len(rows) > limit}


def self_test(exercise_folder: Path, grading: Path, ex: dict[str, Any]) -> dict[str, Any]:
    """The reference (``grading/<id>/solution.tmdl``) must pass and every ``wrong-*.tmdl`` fail."""
    return {"solution": grade((grading / SOLUTION_FILE).read_text(encoding="utf-8"), exercise_folder, ex),
            "wrong": {p.name: grade(p.read_text(encoding="utf-8"), exercise_folder, ex)
                      for p in sorted(grading.glob(WRONG_GLOB))}}


_MODEL_CHECKS = {"hierarchy": _hierarchy, "perspective": _perspective, "synonyms": _synonyms,
                 "field_parameter": _field_parameter, "aggregation": _aggregation}
