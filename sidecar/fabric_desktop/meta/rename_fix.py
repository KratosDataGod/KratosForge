"""Rename a column and fix the entity files that read it (WR-1167, "Rename and fix them" in Impact).

Impact already lists what a rename breaks. This works out, for the entity files it can safely change, the
exact lines that change, shows them (``preview``), and then writes them (``apply``) only if no file changed
since the preview. Nothing runs and no workspace changes.

What changes, and only this:

* The entity that writes the column. Its contract names the column by the new name, and every value in
  its own file that names the column (a key, a check, a ``[[derive]]`` expression, a lookup's ``as``, the
  watermark, and so on) takes the new name too. A column read from the source keeps reading the source's
  name, through ``[source] rename``.
* Each entity that reads that entity as its source and reads the column. It gets one
  ``[source] rename`` entry back to the old name, so its own file, and everything built from it, reads the
  column as before.

Everything else Impact lists stays with the person: Python (``transforms/``) is never opened for
writing, nor is anything outside the project's entity files. A lookup or check in another entity that
names the column, and the semantic model, are listed for them too.

Each file is changed line by line and kept as it was otherwise: comments, layout, encoding and line
endings (CRLF stays CRLF). A changed file must parse to exactly the change worked out from its parsed
form; when it doesn't (the file sets something in a way a line-by-line change can't follow), that file
isn't offered, and the preview says so.
"""

from __future__ import annotations

import difflib
import hashlib
import importlib
import re
import shutil
import sys
import tempfile
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..jsonfile import write_bytes
from . import change_impact, lineage
from .project import Project, entity_name_problem, validate

# Values never renamed in an entity file: what names the entity, and where its source is.
_KEEP_TOP = {"name", "owner", "description"}
_KEEP_SOURCE = {"files", "landing", "table", "link", "entity", "mirrors", "rename"}
_FIXABLE_HOW = {"source", "derived", "lookup"}
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
_HEADER = re.compile(r"\s*\[\[?\s*([^\]]+?)\s*\]\]?\s*(#.*)?")  # fullmatch on a line without its line break
_KEY_LINE = re.compile(r"""^(\s*)("?)([A-Za-z0-9_.-]+)\2(\s*=)""")


class RenameFixError(ValueError):
    """The rename can't be fixed here, or a file changed since the preview. Nothing was written."""


def _word(column: str) -> re.Pattern[str]:
    # Not after a dot: silver.customers.customer_id names another table's column, which stays.
    return re.compile(rf"(?<![A-Za-z0-9_.]){re.escape(column)}(?![A-Za-z0-9_])")


_SQL_TEXT = re.compile(r"('(?:[^']|'')*')")


def _swap(value: str, column: str, new: str) -> str:
    """``column`` renamed in ``value``, except inside SQL text in single quotes ('amount', with '' for a quote):
    a check that compares with the word 'amount' keeps comparing with it."""
    parts = _SQL_TEXT.split(value)
    return "".join(p if n % 2 else _word(column).sub(new, p) for n, p in enumerate(parts))


def _renamed_spec(spec: Any, column: str, new: str, path: tuple[str, ...] = ()) -> Any:
    """``spec`` with every string value naming ``column`` taking ``new``, and the contract's key renamed;
    what names the entity and its source is left alone."""
    if isinstance(spec, dict):
        out = {}
        for k, v in spec.items():
            here = (*path, k)
            if (not path and k in _KEEP_TOP) or (path == ("source",) and k in _KEEP_SOURCE):
                out[k] = v
                continue
            key = new if path == ("contract", "columns") and k == column else k
            out[key] = _renamed_spec(v, column, new, here)
        return out
    if isinstance(spec, list):
        return [_renamed_spec(v, column, new, path) for v in spec]
    if isinstance(spec, str):
        return _swap(spec, column, new)
    return spec


def _lines(text: str) -> list[str]:
    return text.splitlines(keepends=True)


def _eol(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _inline(mapping: dict[str, str]) -> str:
    return "{ " + ", ".join(f'"{k}" = "{v}"' for k, v in mapping.items()) + " }"


def _set_rename(lines: list[str], mapping: dict[str, str], eol: str) -> list[str]:
    """``lines`` with ``[source] rename`` set to ``mapping``: the one-line rename replaced in place, or a new
    line put right after the ``[source]`` header."""
    section = None
    for n, line in enumerate(lines):
        m = _HEADER.fullmatch(line.rstrip("\r\n"))
        if m:
            section = m.group(1)
            continue
        if section == "source" and re.match(r"^\s*rename\s*=", line):
            indent = line[:len(line) - len(line.lstrip())]
            end = line[len(line.rstrip("\r\n")):] or eol
            return [*lines[:n], f"{indent}rename = {_inline(mapping)}{end}", *lines[n + 1:]]
    for n, line in enumerate(lines):
        m = _HEADER.fullmatch(line.rstrip("\r\n"))
        if m and m.group(1) == "source":
            if not line.endswith(("\n", "\r")):
                lines = [*lines[:n], line + eol, *lines[n + 1:]]
            return [*lines[:n + 1], f"rename = {_inline(mapping)}{eol}", *lines[n + 1:]]
    raise RenameFixError("no [source] section")


def _owner_lines(lines: list[str], column: str, new: str) -> list[str]:
    """Every line of the owner's file with the column renamed: the contract's key, and each string that names
    it, except the lines that name the entity or its source. Comments change too; they don't count."""
    out: list[str] = []
    section = None
    for line in lines:
        m = _HEADER.fullmatch(line.rstrip("\r\n"))
        if m:
            section = m.group(1)
            out.append(line)
            continue
        k = _KEY_LINE.match(line)
        key = k.group(3) if k else None
        if (section is None and key in _KEEP_TOP) or (section == "source" and key in _KEEP_SOURCE):
            out.append(line)
            continue
        if section == "contract.columns" and key == column:
            line = line[:k.start(3)] + new + line[k.end(3):]  # type: ignore[union-attr]
        out.append(_swap_strings(line, column, new))
    return out


_STRING = re.compile(r'"(?:[^"\\]|\\.)*"|\'[^\']*\'')


def _swap_strings(line: str, column: str, new: str) -> str:
    """``column`` renamed inside each quoted string on ``line`` that comes after its ``=``; keys stay."""
    def inside(s: re.Match[str]) -> str:  # the string's own quotes stay out of the SQL text check
        text = s.group(0)
        return text[0] + _swap(text[1:-1], column, new) + text[-1]

    eq = line.find("=")
    if eq < 0:
        return _STRING.sub(inside, line)  # a line inside a list
    return line[:eq] + _STRING.sub(inside, line[eq:])


def _diff(before: list[str], after: list[str]) -> list[dict[str, Any]]:
    """The lines that differ, by their number in the new file (from 1), as old and new; an added line has no
    old. Line endings aren't shown: they don't change."""
    out: list[dict[str, Any]] = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=before, b=after, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        olds, news = before[i1:i2], after[j1:j2]
        for n in range(max(len(olds), len(news))):
            out.append({"line": j1 + min(n, max(len(news) - 1, 0)) + 1,
                        "old": olds[n].rstrip("\r\n") if n < len(olds) else None,
                        "new": news[n].rstrip("\r\n") if n < len(news) else None})
    return out


def _fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _plan(project: Project, name: str, column: str, new: str) -> dict[str, Any]:
    if name not in project.entities:
        raise LookupError(f"No entity {name}")
    if not isinstance(new, str) or not _NAME.fullmatch(new):
        raise RenameFixError(f"{str(new)[:80]!r} can't be a column name here. Use letters, digits and underscores, "
                             "starting with a letter or underscore.")
    cols = lineage.entity_columns(project, name)
    if column not in cols:
        raise LookupError(f"{name} doesn't write {column}")
    rec = cols[column]
    if new == column:
        raise RenameFixError(f"{column} already has that name. Type a different new name.")
    if new in cols:
        raise RenameFixError(f"{name} already has a column {new}. Pick another name.")
    if rec["how"] not in _FIXABLE_HOW:
        raise RenameFixError(f"{column} is made by {'your Python' if rec['how'] == 'custom' else 'the framework'}"
                             f"{'' if rec['how'] == 'custom' else ' or a key table'}, so it can't be renamed here. "
                             "Rename it where it's made, then fix the tables that read it by hand.")
    impact = change_impact.column_impact(project, name, column, "rename", new)
    files: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    fixed: set[str] = set()

    def offer(ent: str, why: str, change: Callable[[dict[str, Any], list[str], str], tuple[list[str], dict[str, Any]]]) -> None:
        e = project.entities[ent]
        path = Path(e.path)
        data = path.read_bytes()
        text = data.decode("utf-8")
        eol = _eol(text)
        before = _lines(text)
        spec = tomllib.loads(text)
        try:
            after, want = change(spec, before, eol)
            ok = tomllib.loads("".join(after)) == want
        except (RenameFixError, tomllib.TOMLDecodeError, ValueError):
            ok = False
        if not ok:
            skipped.append({"entity": ent, "path": path.name,
                            "why": "the file sets this in a way a line-by-line change can't follow, so fix it by hand"})
            return
        fixed.add(ent)
        files.append({"entity": ent, "path": path.relative_to(project.root).as_posix(), "why": why, "lines": _diff(before, after),
                      "fingerprint": _fingerprint(data), "text": "".join(after)})

    def own(spec: dict[str, Any], before: list[str], eol: str) -> tuple[list[str], dict[str, Any]]:
        want = _renamed_spec(spec, column, new)
        after = _owner_lines(before, column, new)
        if rec["how"] == "source":
            src = dict(spec.get("source", {}).get("rename") or {})
            old_src = next((k for k, v in src.items() if v == column), column)
            src[old_src] = new
            want.setdefault("source", {})["rename"] = src
            after = _set_rename(after, src, eol)
        elif isinstance(spec.get("source", {}).get("rename"), dict) and column in spec["source"]["rename"].values():
            raise RenameFixError("a derived or looked-up column that a rename also names")
        return after, want

    offer(name, "the column itself, and what its own file names it in", own)

    def reader(spec: dict[str, Any], before: list[str], eol: str) -> tuple[list[str], dict[str, Any]]:
        src = dict(spec.get("source", {}).get("rename") or {})
        if column in src:  # it renamed the column already: now it comes in under the new name
            src = {(new if k == column else k): v for k, v in src.items()}
        elif new in src or column in src.values():
            raise RenameFixError("its rename already uses one of the names")
        else:
            src[new] = column
        want = {**spec, "source": {**spec["source"], "rename": src}}
        return _set_rename(list(before), src, eol), want

    for ent in sorted(project.entities):
        if ent == name:
            continue
        s = project.entities[ent].spec.get("source")
        if isinstance(s, dict) and s.get("entity") == name and any(
                i.get("entity") == name and i.get("column") == column
                for r in lineage.entity_columns(project, ent).values() for i in r["inputs"]):
            offer(ent, f"reads {column} from {name}; it gets a [source] rename back to the old name", reader)

    readers = fixed - {name}

    def insulated(item: dict[str, Any]) -> bool:
        """A Check further on from a reader that now renames the column back: it reads what it read before."""
        return item["severity"] == "check" and any(c.rsplit(".", 1)[0] in readers for c in item.get("chain", []))

    left = [i for i in impact["items"] if not (i["kind"] == "table" and i.get("entity") in fixed) and not insulated(i)]
    # The semantic model reads the last layer. When the renamed table isn't on it and no table there is left
    # broken, the model reads the same names as before.
    last = project.layer_names()[-1] if project.layers else None
    if project.entities[name].layer != last and not any(i["kind"] == "table" and i["severity"] == "breaks" for i in left):
        left = [i for i in left if i["kind"] != "model"]
    return {"entity": name, "column": column, "new_name": new, "files": files, "skipped": skipped, "left": left,
            "counts": impact["counts"], "gate": _gate_after(project, files)}


def _gate_after(project: Project, files: list[dict[str, Any]]) -> list[str]:
    """The save gate's new problems if every offered file were written: checked on a copy of the project's
    files in a temporary folder, never on the project."""
    if not files:
        return []
    root = Path(project.root)
    before = set(validate(project))
    # Loading a project puts its folder first on the import path and forgets the transforms modules
    # (Project.purge_code), so the copy's would win from then on and a run's would be dropped mid-run.
    # Both are put back as they were, whatever happens.
    path_was = list(sys.path)
    mods_was = {m: mod for m, mod in sys.modules.items() if m == "transforms" or m.startswith("transforms.")}
    try:
        with tempfile.TemporaryDirectory(prefix="kf-rename-") as tmp:
            copy = Path(tmp) / "p"
            shutil.copytree(root, copy, ignore=shutil.ignore_patterns(".local", ".git", "__pycache__", "*.delta"))
            for f in files:
                (copy / f["path"]).write_bytes(f["text"].encode("utf-8"))
            after = validate(Project(copy))
    finally:
        sys.path[:] = path_was
        for m in [m for m in sys.modules if m == "transforms" or m.startswith("transforms.")]:
            del sys.modules[m]
        sys.modules.update(mods_was)
        importlib.invalidate_caches()
    return [p for p in after if p not in before]


def preview(project: Project, name: str, column: str, new: str) -> dict[str, Any]:
    """What renaming ``name.column`` to ``new`` would write, file by file and line by line, and what's left for
    the person. Writes nothing. Each file carries the fingerprint ``apply`` checks."""
    plan = _plan(project, name, column, new)
    for f in plan["files"]:
        f.pop("text")
    return plan


def apply(project: Project, name: str, column: str, new: str, fingerprints: dict[str, str]) -> dict[str, Any]:
    """Write the files the preview showed, for the entities named in ``fingerprints`` ({entity: fingerprint}),
    only when each is still byte for byte what the preview read. If any changed, or one isn't on offer any
    more, nothing is written. Returns the files written."""
    if not isinstance(fingerprints, dict) or not fingerprints:
        raise RenameFixError("Pick at least one file to fix.")
    plan = _plan(project, name, column, new)
    on_offer = {f["entity"]: f for f in plan["files"]}
    chosen = []
    for ent, fp in fingerprints.items():
        if entity_name_problem(str(ent)) or ent not in on_offer or on_offer[ent]["fingerprint"] != fp:
            raise RenameFixError(f"{str(ent)[:120]} changed since the preview, so nothing was written. Look at the "
                                 "preview again, then choose again.")
        chosen.append(on_offer[ent])
    if name not in fingerprints:
        raise RenameFixError(f"The rename itself is the change to {name}, so its file can't be left out.")
    written: list[tuple[Path, bytes]] = []
    try:
        for f in chosen:
            path = Path(project.entities[f["entity"]].path)
            was = path.read_bytes()
            if _fingerprint(was) != f["fingerprint"]:  # changed between the check above and now
                raise RenameFixError(f"{f['entity']} changed since the preview, so nothing was written. "
                                     "Look at the preview again, then choose again.")
            write_bytes(path, f["text"].encode("utf-8"))
            written.append((path, was))
    except BaseException:
        for path, was in reversed(written):
            write_bytes(path, was)
        raise
    return {"written": [f["path"] for f in chosen]}
