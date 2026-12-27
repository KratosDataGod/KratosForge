"""Deterministic analyzers (OE-001): identical notebooks, repeated copy ingestion, full refreshes.

Every analyzer takes the workloads (inventory.py) and a context (usage by item, price, now) and
returns opportunities (model.py). Code is parsed, never run. A match is called *proven* only when
the evidence shows it exactly; anything the engine can't see is named in the opportunity's
validation steps instead of being assumed.

- :func:`duplicate_notebooks`: notebooks whose code is the same once comments, docstrings, spacing
  and SQL letter case are set aside (Python is compared by its syntax tree, not its text). Names
  are never compared.
- :func:`near_duplicate_notebooks`: notebooks that share most of their cells (the same once set aside
  as above) but not all. Which cells differ is evidence; what that difference does isn't known from
  the code, so nothing is marked to remove and no capacity is claimed.
- :func:`repeated_copies`: Copy activities in different pipelines that read the same source,
  into the same sink (the same data moved twice) or into different sinks (extracted twice).
- :func:`full_refreshes`: workloads that run on a schedule and rewrite whole tables: a notebook
  overwrite with no replaceWhere (rule NB007), an INSERT OVERWRITE or CREATE OR REPLACE TABLE ...
  AS SELECT, or a Copy activity whose table action is Overwrite.
"""

from __future__ import annotations

import ast
import bisect
import datetime as dt
import hashlib
import itertools
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from .. import depgraph, magics, notebook_practices
from . import impact, model

_SQL_QUOTED = re.compile(r"""('(?:[^']|'')*'|"(?:[^"]|"")*"|`[^`]*`|\[[^\]]*\])""")
_SQL_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
_PY_COMMENT = re.compile(r"(?m)^\s*#.*$")
_SPACE = re.compile(r"\s+")
_SQL_FULL = re.compile(r"(?is)\b(insert\s+overwrite(?:\s+table\b)?+\s+[\w.`\[\]]++(?!\s*partition)|"
                       r"create\s+or\s+replace\s+table\s+[\w.`\[\]]+[^;]{0,4000}?\bas\s+select)\b")
_SPARK_SQL = re.compile(r"""(?is)\bspark\.sql\(\s*(?:[rfbu]{0,2})(\"\"\"|'''|"|')(.*?)\1""")
_VOLATILE = {"annotations", "description"}
MAX_SQL_SCAN = 200_000  # characters of one cell searched for full rewrites, so a huge cell can't stall the scan
_ONLY_NB007 = {r.id: {"enabled": r.id == "NB007"} for r in notebook_practices.RULES}
INVENTORY = "KratosForge workspace inventory (item definitions read with getDefinition)"


@dataclass
class Context:
    usage: dict[tuple[str, str], dict[str, Any]]
    now: dt.datetime
    price: dict[str, Any] | None = None


# ---- normalizing code


def _strip_docstrings(tree: ast.AST) -> ast.AST:
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            node.body = body[1:] or [ast.Pass()]  # type: ignore[attr-defined]
    return tree


def _sql_norm(text: str) -> str:
    """SQL with comments and spacing set aside and keywords and names lowercased. String literals
    ('EU' is not 'eu') and quoted names are kept exactly as written."""
    out = []
    for i, part in enumerate(_SQL_QUOTED.split(text)):
        if i % 2:  # a quoted literal or name: kept as is
            out.append(part)
        else:
            out.append(_SPACE.sub(" ", _SQL_COMMENT.sub(" ", part)).lower())
    return "".join(out).strip()


def normalize_cell(source: str) -> str:
    """A cell's code with what doesn't change what it does set aside: comments, docstrings, spacing,
    and the letter case of SQL. Python is compared by its syntax tree. Empty when the cell has no code."""
    cell = magics.cell(source)
    body = cell.body
    if cell.language == "sql":
        return "sql:" + _sql_norm(body)
    if cell.language == "python":
        try:
            tree = _strip_docstrings(ast.parse(body))
        except SyntaxError:
            return "text:" + _SPACE.sub(" ", _PY_COMMENT.sub("", body)).strip()
        if not getattr(tree, "body", None) or all(isinstance(n, ast.Pass) for n in tree.body):  # type: ignore[attr-defined]
            return ""
        return "py:" + ast.dump(tree, include_attributes=False)
    return f"{cell.language}:" + _SPACE.sub(" ", body).strip()


def code_fingerprint(cells: list[str]) -> str | None:
    """The same for two notebooks whose code does the same, cell by cell. None for a notebook with no code."""
    norm = [n for n in (normalize_cell(c) for c in cells) if n]
    if not norm:
        return None
    return hashlib.sha256("\n\x00".join(norm).encode()).hexdigest()


def _tables(cells: list[str]) -> tuple[list[str], list[str]]:
    reads: set[str] = set()
    writes: set[str] = set()
    for c in cells:
        a = depgraph.analyze(c)
        reads.update(r["name"] for r in a["reads"] if r.get("kind") == "table")
        writes.update(r["name"] for r in a["writes"] if r.get("kind") == "table")
    return sorted(reads), sorted(writes)


def _runs_text(w: dict[str, Any]) -> str:
    r = w["runs"]
    if not r["read"]:
        return "run history not read"
    secs = f", {r['seconds_total']:.0f} s in total" if r["seconds_total"] else ""
    return f"{r['runs']} run(s) in the last {r['days']} days ({r['scheduled']} scheduled){secs}"


def _run_evidence(ws: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [model.evidence("run_history", f"{w['name']}: {_runs_text(w)}", impact.JOB_HISTORY,
                           item_id=w["item_id"], runs=w["runs"]) for w in ws]


def _open(ws: list[dict[str, Any]], label: str) -> dict[str, Any]:
    return {"kind": "inspect", "label": label, "items": [{"workspace_id": w.get("workspace_id"), "item_id": w["item_id"],
                                                          "type": w["type"], "name": w["name"]} for w in ws]}


# ---- 3.1 identical notebooks


def duplicate_notebooks(workloads: list[dict[str, Any]], ctx: Context) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for w in workloads:
        if w["type"] == "Notebook" and w["definition"] == "read":
            fp = code_fingerprint(w.get("cells") or [])
            if fp:
                groups[fp].append(w)
    out = []
    for fp, same in groups.items():
        if len(same) < 2:
            continue
        by_lh: dict[str | None, list[dict[str, Any]]] = defaultdict(list)
        for w in same:
            by_lh[w.get("default_lakehouse")].append(w)
        reads, writes = _tables(same[0].get("cells") or [])
        # Only notebooks on the same, known default lakehouse process the same data; only those
        # can be duplicates, and only one of them is ever marked to remove.
        for lh, group in by_lh.items():
            if lh is not None and len(group) >= 2:
                out.append(_duplicate(group, fp, reads, writes, ctx=ctx))
        unknown = by_lh.get(None, [])
        if len(unknown) >= 2:
            out.append(_suspected(unknown, fp))
        known = [w for lh, group in by_lh.items() if lh is not None for w in group]
        if len({w["default_lakehouse"] for w in known}) >= 2:
            out.append(_same_code_other_data(known, fp, reads, writes))
    return out


def _keep_order(w: dict[str, Any]) -> tuple[int, int, str]:
    r = w["runs"]
    return (-(r["runs"] or 0), -(r["scheduled"] or 0), w["name"].lower())


def _duplicate(same: list[dict[str, Any]], fp: str, reads: list[str], writes: list[str], *, ctx: Context) -> dict[str, Any]:
    keep, *rest = sorted(same, key=_keep_order)
    running = [w for w in rest if w["runs"]["read"] and (w["runs"]["runs"] or 0) > 0]
    unread = [w for w in rest if not w["runs"]["read"]]
    names = ", ".join(w["name"] for w in rest)
    ev = [model.evidence("identical_code", f"{len(same)} notebooks have the same code once comments, spacing and "
                         "docstrings are set aside, compared cell by cell", INVENTORY, fingerprint=fp[:16],
                         items=[w["item_id"] for w in same], cells=len(same[0].get("cells") or []))]
    ev.append(model.evidence("same_lakehouse", "They all have the same default lakehouse, and the same code, so "
                             "they read and write the same tables", INVENTORY, lakehouse=same[0].get("default_lakehouse")))
    if reads or writes:
        ev.append(model.evidence("tables", f"Reads {', '.join(reads) or 'no named table'}; writes "
                                 f"{', '.join(writes) or 'no named table'}", "notebook code, read by depgraph",
                                 reads=reads, writes=writes))
    ev += _run_evidence(same)
    validation = ["Check nothing else calls the copies by name (pipelines, notebookutils.notebook.run, schedules).",
                  ("Run the kept notebook once and compare its output tables with the last run of each copy "
                   "(row counts and content).")]
    if unread:
        validation.append("Read the run history of " + ", ".join(w["name"] for w in unread) + "; it couldn't be read.")
    if running:
        title = f"{len(running) + 1} notebooks do the same work: keep {keep['name']}"
        rec = (f"Keep {keep['name']}. Stop the schedules of {', '.join(w['name'] for w in running)} and point "
               "anything that calls them at the kept notebook, then retire the copies.")
    else:
        title = f"Copies of {keep['name']} that don't run: {names}"
        rec = f"Keep {keep['name']}. Retire {names}: they hold the same code and didn't run in the period read."
    return model.make(
        rule="OE-DUP-NB", category="duplicate_processing", action="eliminate", title=title,
        artifacts=[model.artifact(keep, "keep")] + [model.artifact(w, "remove") for w in rest],
        current=f"{len(same)} notebooks with identical code: {', '.join(w['name'] for w in same)}.",
        problem="The same transformation is kept, and possibly run, more than once.",
        evidence=ev, recommendation=rec,
        alternatives=["Keep both if they must stay isolated (separate owners, security or release cycles); record why.",
                      "Turn the shared code into one parameterized notebook that each caller runs."],
        effort="low", risk="low" if not running else "medium",
        confidence="high" if unread else "proven",
        validation=validation, rollback="Turn the copy's schedule back on; nothing is deleted until the copy is "
                                        "retired, and retiring is a separate, confirmed step in Fabric.",
        source="duplicate notebook analyzer (OE-001)", next_step=_open(same, "Compare the notebooks"),
        affects=[w["item_id"] for w in running],
        impact=impact.avoidable(running, ctx.usage, ctx.now, price=ctx.price) if running
        else {"basis": "no runs to avoid", "note": "The copies didn't run in the period read; retiring them saves "
                                                   "maintenance and confusion, not capacity."})


def _suspected(same: list[dict[str, Any]], fp: str) -> dict[str, Any]:
    """The same code with no default lakehouse in any definition: what data each reads isn't known,
    so nothing is marked to remove and no saving is claimed until someone checks."""
    return model.make(
        rule="OE-DUP-NB-SUSPECT", category="duplicate_processing", action="consolidate",
        title=f"{len(same)} notebooks have the same code; check whether they process the same data",
        artifacts=[model.artifact(w, "reads") for w in same],
        current=f"The same code is kept in {len(same)} notebooks with no default lakehouse.",
        problem="They may run the same work twice, or the same code on different data; their definitions don't say which.",
        evidence=[model.evidence("identical_code", "Same code once comments, spacing and docstrings are set aside",
                                 INVENTORY, fingerprint=fp[:16], items=[w["item_id"] for w in same]),
                  model.evidence("no_default_lakehouse", "None of them has a default lakehouse in its definition, "
                                 "so which data each one reads can't be told from the code", INVENTORY)]
        + _run_evidence(same),
        recommendation="Check what each notebook reads when it runs (parameters, attached lakehouse, paths). If they "
                       "read the same data, keep one; if not, make one notebook with the data as a parameter.",
        alternatives=["Leave them if each team owns its copy on purpose; record why."],
        effort="low", risk="low", confidence="medium",
        validation=["Confirm which lakehouse or paths each notebook uses at run time before changing anything."],
        rollback="Nothing changes until the check is done.",
        source="duplicate notebook analyzer (OE-001)", next_step=_open(same, "Compare the notebooks"), affects=[],
        impact={"basis": "not known yet", "note": "No capacity is claimed until it is confirmed they process the same data."})


def _same_code_other_data(same: list[dict[str, Any]], fp: str, reads: list[str], writes: list[str]) -> dict[str, Any]:
    return model.make(
        rule="OE-DUP-NB-PARAM", category="duplicate_processing", action="consolidate",
        title=f"{len(same)} notebooks share code but use different lakehouses",
        artifacts=[model.artifact(w, "change") for w in same],
        current=f"The same code is kept in {len(same)} notebooks, each with its own default lakehouse.",
        problem="Each copy has to be changed and tested on its own; they drift apart over time.",
        evidence=[model.evidence("identical_code", "Same code once comments, spacing and docstrings are set aside",
                                 INVENTORY, fingerprint=fp[:16], items=[w["item_id"] for w in same]),
                  model.evidence("different_lakehouses", "Their default lakehouses differ, so they process "
                                 "different data: this is not duplicate processing", INVENTORY,
                                 lakehouses=sorted({str(w.get("default_lakehouse")) for w in same}))],
        recommendation="Keep one notebook with the lakehouse as a parameter, and run it once per lakehouse.",
        alternatives=["Leave them as they are if each team owns its copy on purpose."],
        effort="medium", risk="low", confidence="proven",
        validation=["Run the parameterized notebook for each lakehouse and compare its outputs with the copy it replaces."],
        rollback="Keep the copies until the parameterized notebook has run cleanly for each lakehouse.",
        source="duplicate notebook analyzer (OE-001)", next_step=_open(same, "Compare the notebooks"), affects=[],
        impact={"basis": "maintenance", "note": "No capacity is avoided: each copy processes its own data."})


# ---- 3.1b near-identical notebooks

NEAR_SHARE = 0.8  # at least this share of the larger notebook's cells is the same in the other
NEAR_MIN_CELLS = 3  # fewer cells than this is too little code to call two notebooks near copies
NEAR_COMMON = 50  # a cell in more notebooks than this doesn't make two of them candidates; see _template_groups
NEAR_MAX = 200  # pairs reported per assessment, most alike first; the rest are counted in the last one's evidence


def _cell_keys(cells: list[str]) -> list[str]:
    return [hashlib.sha256(n.encode()).hexdigest()[:16] for n in (normalize_cell(c) for c in cells) if n]


def near_duplicate_notebooks(workloads: list[dict[str, Any]], ctx: Context) -> list[dict[str, Any]]:
    """Pairs of notebooks whose code is mostly the same, cell for cell, but not identical (those are
    duplicate_notebooks'). Only pairs that share a cell outside common cells are compared, so the
    work grows with what is shared, not with every pair. Notebooks made mostly of common cells (many
    copies of one template) are reported as groups instead, by _template_groups."""
    keyed = []
    for w in workloads:
        if w["type"] == "Notebook" and w["definition"] == "read":
            keys = _cell_keys(w.get("cells") or [])
            if len(keys) >= NEAR_MIN_CELLS:
                keyed.append((w, keys, Counter(keys)))
    holders: dict[str, list[int]] = defaultdict(list)
    for i, (_, keys, _) in enumerate(keyed):
        for k in set(keys):
            holders[k].append(i)
    common = {k for k, ids in holders.items() if len(ids) > NEAR_COMMON}
    groups, grouped = _template_groups(keyed, common)
    pairs: set[tuple[int, int]] = set()
    for ids in holders.values():
        if len(ids) <= NEAR_COMMON:
            pairs.update((a, b) for n, a in enumerate(ids) for b in ids[n + 1:])
    found = []
    for a, b in pairs:
        if grouped.get(a) is not None and grouped.get(a) == grouped.get(b):
            continue  # both are in one template group, which is reported as a whole
        (wa, ka, ca), (wb, kb, cb) = keyed[a], keyed[b]
        if ka == kb:
            continue  # identical: duplicate_notebooks reports it
        shared = sum((ca & cb).values())
        if shared / max(len(ka), len(kb)) >= NEAR_SHARE:
            found.append((shared / max(len(ka), len(kb)), wa, ka, wb, kb, shared))
    found.sort(key=lambda f: (-f[0], sorted((f[1]["item_id"], f[3]["item_id"]))))
    return groups + [_near(wa, ka, wb, kb, shared, left=len(found) - NEAR_MAX if n == NEAR_MAX - 1 else 0)
                     for n, (_, wa, ka, wb, kb, shared) in enumerate(found[:NEAR_MAX])]


def _template_groups(keyed: list[tuple[dict[str, Any], list[str], Counter[str]]],
                     common: set[str]) -> tuple[list[dict[str, Any]], dict[int, int]]:
    """Notebooks whose cells are mostly common cells (each in more than NEAR_COMMON notebooks) are
    copies of a template, which pairs can't find: report each template's copies once. The set of
    common cells the most notebooks hold is the first template. A notebook joins the first template
    that is at least NEAR_SHARE of its cells and of which it holds at least NEAR_SHARE, so a copy
    missing a cell or two still counts, whatever order the copies are read in; one that joins none
    starts a template of its own. Returns the findings and, for each grouped notebook, its group."""
    by_set: dict[frozenset[str], list[int]] = defaultdict(list)
    for i, (_, keys, _) in enumerate(keyed):
        held = frozenset(k for k in keys if k in common)
        if len(held) >= NEAR_MIN_CELLS and sum(k in held for k in keys) / len(keys) >= NEAR_SHARE:
            by_set[held].append(i)
    order = lambda ids: (-len(ids), sorted(keyed[i][0]["item_id"] for i in ids))  # noqa: E731
    templates: list[tuple[frozenset[str], list[int]]] = []
    by_use = sorted(by_set.items(), key=lambda g: (-len(g[1]), -len(g[0]), sorted(keyed[i][0]["item_id"] for i in g[1])))
    for held, ids in by_use:
        left_over = []
        for i in ids:
            keys = keyed[i][1]
            for core, members in templates[:NEAR_MAX]:  # past these, groups are only counted
                same = len(core & held)
                if same >= NEAR_MIN_CELLS and same / max(len(keys), len(core)) >= NEAR_SHARE:
                    members.append(i)
                    break
            else:
                left_over.append(i)
        if left_over:
            templates.append((held, left_over))
    groups = [(core, ids) for core, ids in templates
              if len(ids) >= 2 and len({tuple(keyed[i][1]) for i in ids}) > 1]  # all identical: duplicate_notebooks
    groups.sort(key=lambda g: order(g[1]))
    grouped = {i: n for n, (_, ids) in enumerate(groups) for i in ids}
    return [_near_group([keyed[i] for i in ids], core, left=len(groups) - NEAR_MAX if n == NEAR_MAX - 1 else 0)
            for n, (core, ids) in enumerate(groups[:NEAR_MAX])], grouped


def _near(wa: dict[str, Any], ka: list[str], wb: dict[str, Any], kb: list[str], shared: int, *, left: int) -> dict[str, Any]:
    a, b = sorted(((wa, ka), (wb, kb)), key=lambda p: (p[0]["name"].lower(), p[0]["item_id"]))
    (wa, ka), (wb, kb) = a, b
    set_a, set_b = set(ka), set(kb)
    only_a = [i + 1 for i, k in enumerate(ka) if k not in set_b]
    only_b = [i + 1 for i, k in enumerate(kb) if k not in set_a]
    same_lh = wa.get("default_lakehouse") is not None and wa.get("default_lakehouse") == wb.get("default_lakehouse")
    differ = ", and ".join(f"{w['name']} has its own {_cells(xs)}" for w, xs in ((wa, only_a), (wb, only_b)) if xs)
    ev = [model.evidence("near_identical_code", f"{shared} of {max(len(ka), len(kb))} code cells are the same once "
                         "comments, spacing and docstrings are set aside. " + (f"{differ}." if differ else "They hold the same cells in another order."),
                         INVENTORY, items=[wa["item_id"], wb["item_id"]], shared=shared, cells=[len(ka), len(kb)],
                         only=[only_a, only_b]),
          model.evidence("same_lakehouse" if same_lh else "lakehouses",
                         "They have the same default lakehouse" if same_lh else
                         "Their default lakehouses differ or aren't set, so they may process different data",
                         INVENTORY, lakehouses=[wa.get("default_lakehouse"), wb.get("default_lakehouse")])]
    ev += _run_evidence([wa, wb])
    if left > 0:
        more = "1 more near-identical pair wasn't listed" if left == 1 else f"{left} more near-identical pairs weren't listed"
        ev.append(model.evidence("more_pairs", f"{more}, because only the {NEAR_MAX} most alike are.",
                                 "near-identical notebook analyzer", left=left))
    return model.make(
        rule="OE-NEAR-NB", category="duplicate_processing", action="consolidate",
        title=f"{wa['name']} and {wb['name']} are mostly the same code",
        artifacts=[model.artifact(wa, "change"), model.artifact(wb, "change")],
        current=f"{wa['name']} and {wb['name']} share {shared} code cells, and the rest differ.",
        problem="Mostly copied code is changed and tested twice, and the copies drift apart.",
        evidence=ev,
        recommendation=("Compare the cells that differ. If one is an older copy of the other, keep one. If they differ "
                        "on purpose, for example in a filter, a table or a lakehouse, make one notebook with that as a "
                        "parameter."),
        alternatives=["Leave them if each team owns its copy on purpose, and record why."],
        effort="medium", risk="low", confidence="medium",
        validation=["Read the differing cells in both notebooks before changing anything.",
                    "Run the kept or parameterized notebook and compare its output tables with each copy's last run."],
        rollback="Keep both notebooks until the kept one has run cleanly. This finding changes nothing.",
        source="near-identical notebook analyzer", next_step=_open([wa, wb], "Compare the notebooks"), affects=[],
        impact={"basis": "maintenance", "note": "No capacity saving is claimed, because the notebooks differ and the "
                                                "code doesn't show what that difference does."})


def _near_group(members: list[tuple[dict[str, Any], list[str], Counter[str]]], held: frozenset[str], *,
                left: int) -> dict[str, Any]:
    ws = sorted((w for w, _, _ in members), key=lambda w: (w["name"].lower(), w["item_id"]))
    keys_of = {w["item_id"]: keys for w, keys, _ in members}
    own = {i: [n + 1 for n, k in enumerate(keys) if k not in held] for i, keys in keys_of.items()}
    with_own = sum(1 for w in ws if own[w["item_id"]])
    missing = {i: len(held - set(keys)) for i, keys in keys_of.items()}
    without = sum(1 for w in ws if missing[w["item_id"]])
    own_text = ("1 of them also has cells of its own." if with_own == 1 else
                f"All {with_own} also have cells of their own." if with_own == len(ws) else
                f"{with_own} of them also have cells of their own." if with_own else "")
    lakehouses = {w.get("default_lakehouse") for w in ws}
    same_lh = len(lakehouses) == 1 and None not in lakehouses
    if without:
        code = " ".join(t for t in (
            (f"Each of the {len(ws)} notebooks holds at least {NEAR_SHARE:.0%} of the same {len(held)} code cells "
             "once comments, spacing and docstrings are set aside."),
            ("1 of them leaves some of those cells out." if without == 1 else
             f"{without} of them leave some of those cells out."), own_text) if t)
    else:
        code = (f"{len(held)} code cells are the same in all {len(ws)} notebooks once comments, spacing and "
                "docstrings are set aside. " + (own_text or "Some hold those cells in another order or more than once."))
    ev = [model.evidence("near_identical_code", code,
                         INVENTORY, items=[w["item_id"] for w in ws], shared=len(held),
                         cells=[len(keys_of[w["item_id"]]) for w in ws],
                         only=[own[w["item_id"]] for w in ws], missing=[missing[w["item_id"]] for w in ws]),
          model.evidence("same_lakehouse" if same_lh else "lakehouses",
                         "They all have the same default lakehouse" if same_lh else
                         "Their default lakehouses differ or aren't set, so they may process different data",
                         INVENTORY, lakehouses=[w.get("default_lakehouse") for w in ws])]
    ev += _run_evidence(ws)
    if left > 0:
        more = ("1 more group of near-identical notebooks wasn't listed" if left == 1 else
                f"{left} more groups of near-identical notebooks weren't listed")
        ev.append(model.evidence("more_groups", f"{more}, because only the {NEAR_MAX} largest are.",
                                 "near-identical notebook analyzer", left=left))
    return model.make(
        rule="OE-NEAR-NB", category="duplicate_processing", action="consolidate",
        title=f"{len(ws)} notebooks are mostly the same code",
        artifacts=[model.artifact(w, "change") for w in ws],
        current=(f"{len(ws)} notebooks are copies of the same {len(held)} code cells, though some leave a few of "
                 "them out. Their other cells differ." if without else
                 f"{len(ws)} notebooks share the same {len(held)} code cells, and the rest differ."),
        problem="Mostly copied code is changed and tested once per copy, and the copies drift apart.",
        evidence=ev,
        recommendation=("Compare the cells that differ. If they differ on purpose, for example in a filter, a table "
                        "or a lakehouse, make one notebook with that as a parameter and run it for each case. If "
                        "some are older copies, keep one of those."),
        alternatives=["Leave them if each team owns its copy on purpose, and record why."],
        effort="high", risk="low", confidence="medium",
        validation=["Read the differing cells in the notebooks before changing anything.",
                    ("Run the parameterized notebook for each case and compare its output tables with that copy's "
                     "last run.")],
        rollback="Keep the notebooks until the parameterized one has run cleanly for each case. This finding "
                 "changes nothing.",
        source="near-identical notebook analyzer", next_step=_open(ws, "Compare the notebooks"), affects=[],
        impact={"basis": "maintenance", "note": "No capacity saving is claimed, because the notebooks differ and the "
                                                "code doesn't show what that difference does."})


def _cells(numbers: list[int]) -> str:
    """'cell 4', 'cells 3 and 7', 'cells 3, 7 and 9'; past ten, the rest are counted."""
    shown = [str(n) for n in numbers[:10]]
    if len(numbers) > 10:
        shown.append(f"{len(numbers) - 10} more")
    joined = shown[0] if len(shown) == 1 else f"{', '.join(shown[:-1])} and {shown[-1]}"
    return f"{'cell' if len(numbers) == 1 else 'cells'} {joined}"


# ---- 3.2 / 5 the same data copied twice


def _canon(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _canon(v) for k, v in sorted(value.items()) if k not in _VOLATILE}
    if isinstance(value, list):
        return [_canon(v) for v in value]
    return value


def _sig(value: Any) -> str:
    return json.dumps(_canon(value), sort_keys=True, separators=(",", ":"), default=str)


def _copies(w: dict[str, Any]) -> list[dict[str, Any]]:
    return [a for a in w.get("activities") or [] if a["type"] == "Copy" and not a["inactive"]]


def repeated_copies(workloads: list[dict[str, Any]], ctx: Context) -> list[dict[str, Any]]:
    by_both: dict[tuple[str, str], list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
    by_source: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
    for w in workloads:
        if w["type"] != "DataPipeline" or w["definition"] != "read":
            continue
        for a in _copies(w):
            src, snk = a["type_properties"].get("source"), a["type_properties"].get("sink")
            if not isinstance(src, dict) or not isinstance(snk, dict):
                continue
            by_both[(_sig(src), _sig(snk))].append((w, a))
            by_source[_sig(src)].append((w, a))
    out = []
    paired: set[str] = set()
    for (src, _sink), hits in by_both.items():
        if len({w["item_id"] for w, _ in hits}) < 2:
            continue
        paired.add(src)
        out.append(_copy_opportunity(hits, src, same_sink=True, ctx=ctx))
    for src, hits in by_source.items():
        if src in paired or len({w["item_id"] for w, _ in hits}) < 2:
            continue
        out.append(_copy_opportunity(hits, src, same_sink=False, ctx=ctx))
    return out


def _copy_opportunity(hits: list[tuple[dict[str, Any], dict[str, Any]]], src: str, *, same_sink: bool,
                      ctx: Context) -> dict[str, Any]:
    pipelines = list({w["item_id"]: w for w, _ in hits}.values())
    keep, *rest = sorted(pipelines, key=_keep_order)
    dynamic = "@" in src
    acts = [{"pipeline": w["name"], "item_id": w["item_id"], "activity": a["name"], "path": a["path"]} for w, a in hits]
    ev = [model.evidence("same_source", f"{len(hits)} Copy activities in {len(pipelines)} pipelines read the same "
                         "source (same connection, table or query)" + (" and write the same sink" if same_sink else
                                                                       ", each into its own sink"),
                         INVENTORY, activities=acts, source_settings=json.loads(src))]
    ev += _run_evidence(pipelines)
    whole = [w for w in rest if len(_copies(w)) == 1 and len(w.get("activities") or []) == 1]
    partial = "" if whole and len(whole) == len(rest) else (
        "The Copy is one step of a larger pipeline; its share of the pipeline's run isn't measured yet. "
        "Read the pipeline's activity runs (Monitor > Pipeline runs) to measure it.")
    removed = [w for w in rest if w["runs"]["read"] and (w["runs"]["runs"] or 0) > 0]
    validation = [("Check the copies run at times that let one serve both (the later reader needs the data no "
                   "older than it gets today).")]
    if dynamic:
        validation.insert(0, "The source uses expressions (@...): check they resolve to the same table or query at run time.")
    if same_sink:
        title = f"The same data is copied into the same place by {len(pipelines)} pipelines"
        rec = (f"Keep the copy in {keep['name']}. Remove it from {', '.join(w['name'] for w in rest)}, and make "
               "those pipelines wait for the kept one if they need its data.")
        alts = ["Move the copy into a shared ingestion pipeline every consumer depends on."]
    else:
        title = f"The same source is extracted {len(hits)} times"
        rec = (f"Land the source once (in {keep['name']}) and let the other consumers read it from there, through "
               "a OneLake shortcut if they're in another lakehouse.")
        alts = ["Keep separate extracts if a consumer needs a different point in time or must not depend on another team.",
                "Use incremental extraction (a watermark) so each extract moves less."]
        validation.append("Check each sink's consumers can read the shared copy (permissions, schema, freshness).")
    return model.make(
        rule="OE-DUP-COPY" if same_sink else "OE-REPEAT-EXTRACT", category="redundant_data_movement",
        action="eliminate" if same_sink else "consolidate", title=title,
        artifacts=[model.artifact(keep, "keep")] + [model.artifact(w, "change") for w in rest],
        current=f"Copy activities: {', '.join(a['pipeline'] + ' / ' + a['activity'] for a in acts)}.",
        problem=("The same rows are read from the source and written to the same table more than once."
                 if same_sink else "The source is read, and the data moved, once per consumer."),
        evidence=ev, recommendation=rec, alternatives=alts, effort="low" if same_sink else "medium",
        risk="medium", confidence="medium" if dynamic else ("high" if same_sink else "medium"),
        validation=validation, rollback="Re-enable the removed Copy activity (set it back to Active); the pipeline "
                                        "definition is versioned in Fabric and in Git when connected.",
        source="pipeline copy analyzer (OE-001)", next_step=_open(pipelines, "Open the pipelines"),
        affects=[w["item_id"] for w in removed],
        key=[f"{w['item_id']}/{a['name']}" for w, a in hits],
        impact=impact.avoidable(removed, ctx.usage, ctx.now, price=ctx.price, partial_reason=partial) if removed
        else {"basis": "no runs to avoid", "note": "The pipelines to change didn't run in the period read."})


# ---- 4.4 / 5 full refreshes


def _sql_full(cells: list[str]) -> list[tuple[int, str]]:
    hits = []
    for n, c in enumerate(cells, 1):
        cell = magics.cell(c)
        texts = [cell.body] if cell.language == "sql" else [m.group(2) for m in _SPARK_SQL.finditer(cell.body)]
        for t in texts:
            for m in _SQL_FULL.finditer(t[:MAX_SQL_SCAN]):
                hits.append((n, _SPACE.sub(" ", m.group(1))[:120]))
    return hits


def full_refreshes(workloads: list[dict[str, Any]], ctx: Context) -> list[dict[str, Any]]:
    out = []
    for w in workloads:
        if w["definition"] != "read" or not w["runs"]["read"] or not w["runs"]["scheduled"]:
            continue
        found: list[dict[str, Any]] = []
        if w["type"] == "Notebook":
            cells = w.get("cells") or []
            for f in notebook_practices.check(cells, scheduled=True, settings=_ONLY_NB007)["findings"]:
                found.append(model.evidence("whole_table_overwrite", f"{f['object']}: {f['rule']} (rule {f['rule_id']})",
                                            "notebook code, read by the notebook best-practice rules",
                                            cell=f["cell"], line=f["line"], rule=f["rule_id"]))
            for cell, text in _sql_full(cells):
                found.append(model.evidence("whole_table_overwrite", f"cell {cell}: {text}", "notebook SQL", cell=cell))
        elif w["type"] == "DataPipeline":
            for a in _copies(w):
                sink = a["type_properties"].get("sink") or {}
                if str(sink.get("tableActionOption") or "").lower() == "overwrite":
                    found.append(model.evidence("copy_overwrite", f"Copy activity {a['name']} overwrites its table on "
                                                "every run", "pipeline definition", activity=a["name"], path=a["path"]))
        if not found:
            continue
        what = "notebook" if w["type"] == "Notebook" else "pipeline"
        out.append(model.make(
            rule="OE-FULL-REFRESH", category="full_refresh", action="optimize_in_place",
            title=f"{w['name']} rewrites whole tables on every scheduled run",
            artifacts=[model.artifact(w, "change")],
            current=f"The {what} ran {w['runs']['scheduled']} time(s) on a schedule in the last {w['runs']['days']} "
                    "days and rewrites every row each time.",
            problem="Unchanged rows are read, rewritten and stored again on every run; each run adds a full new "
                    "set of files until VACUUM.",
            evidence=found + _run_evidence([w]),
            recommendation="Load only what changed: MERGE on the business key, or overwrite only the changed "
                           "partitions (replaceWhere), driven by a watermark column.",
            alternatives=["Keep the full load if the source has no reliable change column and is small; record why.",
                          "Run it less often if consumers don't need every refresh."],
            effort="medium", risk="medium", confidence="medium",
            validation=["Check the source has a reliable change column (modified time, increasing key) or change feed.",
                        ("Run the incremental version beside the full one and compare the target tables "
                         "(row counts and content) before switching."),
                        "Measure both runs' time and CU (before and after) to record the real saving."],
            rollback="Switch the schedule back to the full-load version; a full load rebuilds the table.",
            source="full refresh analyzer (OE-001)",
            next_step={"kind": "run_benchmark", "label": "Measure a full and an incremental run",
                       "items": [{"workspace_id": w.get("workspace_id"), "item_id": w["item_id"], "type": w["type"],
                                  "name": w["name"]}]},
            impact=impact.avoidable([w], ctx.usage, ctx.now, price=ctx.price,
                                    partial_reason="How much an incremental load saves depends on how much of "
                                                   "the data changes between runs; it isn't measured yet.")))
    return out


# ---- 3.2 / 5 the same notebook run by two schedules (OE-011)

NOTEBOOK_ACTIVITIES = ("TridentNotebook", "Notebook")


def notebooks_run_twice(workloads: list[dict[str, Any]], ctx: Context) -> list[dict[str, Any]]:
    """A notebook that runs on its own schedule and is also run by a pipeline that runs on a schedule.
    Only an activity that names the notebook by id (not by an expression) counts, and only when both
    job histories were read and show scheduled runs."""
    notebooks = {(str(w.get("workspace_id") or "").lower(), w["item_id"].lower()): w
                 for w in workloads if w["type"] == "Notebook"}
    by_notebook: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
    for p in workloads:
        if p["type"] != "DataPipeline" or p["definition"] != "read" or not p["runs"]["read"] or not p["runs"]["scheduled"]:
            continue
        for a in p.get("activities") or []:
            if a["type"] not in NOTEBOOK_ACTIVITIES or a["inactive"]:
                continue
            nb_id, ws_id = a["type_properties"].get("notebookId"), a["type_properties"].get("workspaceId")
            if not isinstance(nb_id, str) or not isinstance(ws_id or "", str):
                continue  # named by an expression: which notebook runs isn't known from the definition
            n = notebooks.get((str(ws_id or p.get("workspace_id") or "").lower(), nb_id.lower()))
            if n is not None and n["runs"]["read"] and n["runs"]["scheduled"]:
                by_notebook[n["item_id"]].append((p, a))
    out = []
    for nb_id, runs in by_notebook.items():
        n = next(w for w in workloads if w["item_id"] == nb_id and w["type"] == "Notebook")
        runs.sort(key=lambda r: (r[0]["name"].lower(), r[0]["item_id"], r[1]["path"]))
        own, during = _own_runs(n, list({p["item_id"]: p for p, _ in runs}.values()), ctx.now)
        if own:
            out.append(_run_twice(n, runs, own, during, ctx))
    return out


def _own_runs(n: dict[str, Any], pipelines: list[dict[str, Any]], now: dt.datetime) -> tuple[int, int]:
    """How many of the notebook's scheduled runs its own schedule started, and how many started while
    a pipeline that runs it was running (which may be that pipeline's run, however Fabric labels it).
    (0, 0) when the run times weren't kept, so nothing is claimed."""
    spans = [n["runs"].get("scheduled_spans")] + [p["runs"].get("scheduled_spans") for p in pipelines]
    if any(s is None for s in spans):
        return 0, 0
    busy = sorted((dt.datetime.fromisoformat(a), dt.datetime.fromisoformat(b) if b else now) for p in spans[1:] for a, b in p)
    starts, ends = [a for a, _ in busy], list(itertools.accumulate((b for _, b in busy), max))
    during = 0
    for a, _ in spans[0]:
        t = dt.datetime.fromisoformat(a)
        k = bisect.bisect_right(starts, t)
        if k and ends[k - 1] >= t:
            during += 1
    return len(spans[0]) - during, during


def _run_twice(n: dict[str, Any], runs: list[tuple[dict[str, Any], dict[str, Any]]], own: int, during: int,
               ctx: Context) -> dict[str, Any]:
    pipelines = list({p["item_id"]: p for p, _ in runs}.values())
    ev = [model.evidence("own_schedule", f"{n['name']} ran {_times(own)} on its own schedule in the "
                         f"last {n['runs']['days']} days", impact.JOB_HISTORY, item_id=n["item_id"],
                         scheduled=own, during_pipeline=during)]
    if during:
        ev.append(model.evidence("during_pipeline", (
            "One more of its scheduled runs started while a pipeline that runs it was running, so it isn't counted "
            "as its own." if during == 1 else
            f"Another {during} of its scheduled runs started while a pipeline that runs it was running, so they "
            "aren't counted as its own."), impact.JOB_HISTORY, item_id=n["item_id"], runs=during))
    unsure = False
    for p, a in runs:
        params = a["type_properties"].get("parameters")
        names = sorted(params) if isinstance(params, dict) else []
        unsure = unsure or bool(names) or bool(a.get("container"))
        text = f"Pipeline {p['name']} runs it in activity {a['name']}"
        if a.get("container"):
            text += f", inside {a['container']}, so only when that branch or loop runs"
        if names:
            text += f", passing {_names(names)}, which may change what it reads or writes"
        ev.append(model.evidence("run_by_pipeline", text, "pipeline definition", item_id=p["item_id"],
                                 activity=a["name"], path=a["path"], container=a.get("container"), parameters=names))
    for p in pipelines:
        ev.append(model.evidence("pipeline_schedule", f"{p['name']} ran {_times(p['runs']['scheduled'])} on a schedule "
                                 f"in the last {p['runs']['days']} days", impact.JOB_HISTORY, item_id=p["item_id"],
                                 scheduled=p["runs"]["scheduled"]))
    ev += _run_evidence([n])
    by = pipelines[0]["name"] if len(pipelines) == 1 else f"{len(pipelines)} pipelines"
    return model.make(
        rule="OE-RUN-TWICE", category="scheduling", action="eliminate",
        title=(f"{n['name']} runs on its own schedule and from scheduled pipeline {by}" if len(pipelines) == 1 else
               f"{n['name']} runs on its own schedule and from {len(pipelines)} scheduled pipelines"),
        artifacts=[model.artifact(n, "change")] + [model.artifact(p, "reads") for p in pipelines],
        current=(f"{n['name']} ran {_times(own)} on its own schedule in the last {n['runs']['days']} "
                 + (f"days, and {by}, which runs it, also ran on a schedule." if len(pipelines) == 1 else
                    f"days, and {by} that run it also ran on a schedule.")),
        problem="Two schedules run the same notebook, so the same data can be read and written twice.",
        evidence=ev,
        recommendation=("Keep one trigger. Remove the notebook's own schedule if the pipeline's run is enough, or take "
                        "the notebook out of the pipeline if its own schedule is."),
        alternatives=[("Keep both if the runs pass different parameters or must refresh at different times, and "
                       "record why.")],
        effort="low", risk="low", confidence="low" if unsure else "medium",
        validation=["Check that the pipeline passes nothing that changes what the notebook reads or writes.",
                    ("After removing one trigger, check that the notebook's output tables are still as fresh as "
                     "the people who use them need.")],
        rollback="Turn the removed schedule back on, or put the activity back in the pipeline.",
        source="schedule analyzer (OE-011)", next_step=_open([n, *pipelines], "Open the notebook and pipeline" + ("s" if len(pipelines) > 1 else "")),
        affects=[n["item_id"]],  # only the notebook's runs would be removed, not the pipelines' other work
        impact=impact.avoidable([n], ctx.usage, ctx.now, price=ctx.price,
                                partial_reason="Which of the runs are redundant depends on whether the data changed "
                                               "between them, and that isn't measured yet."))


def _times(n: int) -> str:
    return "once" if n == 1 else f"{n} times"


def _names(names: list[str]) -> str:
    shown = names[:5] + ([f"{len(names) - 5} more"] if len(names) > 5 else [])
    joined = shown[0] if len(shown) == 1 else f"{', '.join(shown[:-1])} and {shown[-1]}"
    return f"parameter{'s' if len(names) > 1 else ''} {joined}"


# ---- 4.2 / 4.3 code that does more work than it needs to, in notebooks that run on a schedule (OE-020)

SLOW_CODE = ("NB003", "NB010", "NB011", "NB018")  # rules about how much work the code makes Spark do
_ONLY_SLOW = {r.id: {"enabled": r.id in SLOW_CODE} for r in notebook_practices.RULES}
SLOW_SHOWN = 10  # findings listed per notebook; the rest are counted


def slow_code(workloads: list[dict[str, Any]], ctx: Context) -> list[dict[str, Any]]:
    """A scheduled notebook whose code the notebook rules flag for doing more work than it needs to:
    collect() or toPandas() without a limit, a table written in a loop, count() again and again, a
    Python UDF. Every scheduled run pays for it, which is what the measured run history shows."""
    out = []
    for w in workloads:
        if w["type"] != "Notebook" or w["definition"] != "read" or not w["runs"]["read"] or not w["runs"]["scheduled"]:
            continue
        found = notebook_practices.check(w.get("cells") or [], scheduled=True, settings=_ONLY_SLOW)["findings"]
        if found:
            out.append(_slow(w, found, ctx))
    return out


def _slow(w: dict[str, Any], found: list[dict[str, Any]], ctx: Context) -> dict[str, Any]:
    found = sorted(found, key=lambda f: (f["cell"], f["line"], f["rule_id"]))
    rules = sorted({f["rule_id"] for f in found})
    ev = [model.evidence("slow_code", f"{f['object']}: {f['rule']} (rule {f['rule_id']}). {f['description']}",
                         "notebook code, read by the notebook best-practice rules", cell=f["cell"], line=f["line"],
                         rule=f["rule_id"]) for f in found[:SLOW_SHOWN]]
    if len(found) > SLOW_SHOWN:
        left = len(found) - SLOW_SHOWN
        ev.append(model.evidence("more_findings", ("1 more finding wasn't listed" if left == 1 else
                                                    f"{left} more findings weren't listed")
                                 + f", because only the first {SLOW_SHOWN} are.", "notebook best-practice rules",
                                 left=left))
    ev += _run_evidence([w])
    many = len(found) > 1
    return model.make(
        rule="OE-SLOW-CODE", category="inefficient_code", action="optimize_in_place",
        title=f"{w['name']} has code that makes every scheduled run do more work",
        artifacts=[model.artifact(w, "change")],
        current=(f"{w['name']} ran {_times(w['runs']['scheduled'])} on a schedule in the last {w['runs']['days']} days, "
                 f"and the notebook rules found {len(found)} place{'s' if many else ''} in its code that "
                 f"make{'' if many else 's'} Spark do more work than it needs to."),
        problem="Each scheduled run pays for the extra work again.",
        evidence=ev,
        recommendation="Fix each place the evidence lists, as its rule describes, starting with the cells that run on "
                       "the most data.",
        alternatives=["Leave a place as it is if it runs on little data, and record why."],
        effort="low" if len(rules) == 1 and not many else "medium", risk="low", confidence="medium",
        validation=["Run the changed notebook beside the current one and compare its output tables.",
                    "Measure both runs' time and CU to record the real saving."],
        rollback="Put the previous version of the notebook back.",
        source="notebook code analyzer (OE-020)",
        next_step={"kind": "run_benchmark", "label": "Measure both versions of the notebook",
                   "items": [{"workspace_id": w.get("workspace_id"), "item_id": w["item_id"], "type": w["type"],
                              "name": w["name"]}]},
        impact=impact.avoidable([w], ctx.usage, ctx.now, price=ctx.price,
                                partial_reason="How much faster the changed code runs depends on the data, and that "
                                               "isn't measured yet."))


# ---- 4.4 a workload whose scheduled runs overlap each other (rest of OE-011)

OVERLAP_MIN = 2  # scheduled runs that started while an earlier one was still running; one alone may be a slow day
SAME_MINUTE = 60  # seconds: a scheduled run this close after another one's start points to a second schedule
OVERLAP_SHOWN = 5  # overlapping starts listed per workload; the rest are counted


def overlapping_runs(workloads: list[dict[str, Any]], ctx: Context) -> list[dict[str, Any]]:
    """A notebook or pipeline whose scheduled runs started while an earlier scheduled run of the same
    item was still running: two schedules on one item, or a schedule more frequent than a run takes.
    Measured from Fabric's start and end times of the runs; a run still going counts as running until now."""
    out = []
    for w in workloads:
        if w["type"] not in ("Notebook", "DataPipeline") or not w["runs"]["read"]:
            continue
        spans = w["runs"].get("scheduled_spans")
        if not spans:
            continue
        hits = _overlaps(spans, ctx.now)
        if len(hits) >= OVERLAP_MIN:
            out.append(_overlap(w, hits, len(spans), ctx))
    return out


def _overlaps(spans: list[list[str | None]], now: dt.datetime) -> list[tuple[dt.datetime, dt.datetime, bool]]:
    """Each scheduled run that started while an earlier one was running: its start, the start of the
    run it overlapped (the latest-ending one so far), and whether it started within SAME_MINUTE of
    the previous run's start."""
    runs = sorted((dt.datetime.fromisoformat(a), dt.datetime.fromisoformat(b) if b else now)
                  for a, b in spans if a)
    hits = []
    busy_start, busy_end = None, None
    prev_start = None
    for a, b in runs:
        if busy_end is not None and busy_start is not None and prev_start is not None and a < busy_end:
            hits.append((a, busy_start, (a - prev_start).total_seconds() <= SAME_MINUTE))
        if busy_end is None or b > busy_end:
            busy_start, busy_end = a, b
        prev_start = a
    return hits


def _overlap(w: dict[str, Any], hits: list[tuple[dt.datetime, dt.datetime, bool]], total: int,
             ctx: Context) -> dict[str, Any]:
    days = w["runs"]["days"]
    close = sum(1 for _, _, near in hits if near)
    kind = "notebook" if w["type"] == "Notebook" else "pipeline"
    ev = [model.evidence("overlapping_runs", f"{len(hits)} of its {total} scheduled runs in the last {days} days "
                         "started while an earlier scheduled run was still running", impact.JOB_HISTORY,
                         item_id=w["item_id"], overlapping=len(hits), scheduled=total, same_minute=close)]
    for a, other, _near in hits[:OVERLAP_SHOWN]:
        ev.append(model.evidence("overlap", f"A run started at {a.isoformat(timespec='seconds')} while the run "
                                 f"started at {other.isoformat(timespec='seconds')} was still running",
                                 impact.JOB_HISTORY, item_id=w["item_id"], start=a.isoformat(timespec="seconds"),
                                 overlapped=other.isoformat(timespec="seconds")))
    if len(hits) > OVERLAP_SHOWN:
        left = len(hits) - OVERLAP_SHOWN
        ev.append(model.evidence("more_overlaps", ("1 more overlapping run wasn't listed" if left == 1 else
                                                   f"{left} more overlapping runs weren't listed")
                                 + f", because only the first {OVERLAP_SHOWN} are.", impact.JOB_HISTORY, left=left))
    if close:
        ev.append(model.evidence("same_minute", (
            "1 of them started within a minute of the run before it" if close == 1 else
            f"{close} of them started within a minute of the run before them")
            + ", which points to a second schedule on the same " + kind + ".", impact.JOB_HISTORY,
            item_id=w["item_id"], runs=close))
    ev += _run_evidence([w])
    return model.make(
        rule="OE-SCHED-OVERLAP", category="scheduling", action="eliminate" if close else "optimize_in_place",
        title=f"{w['name']} starts scheduled runs while its last run is still going",
        artifacts=[model.artifact(w, "change")],
        current=(f"{len(hits)} of {w['name']}'s {total} scheduled runs in the last {days} days started while an "
                 "earlier scheduled run was still running."),
        problem=("Runs of the same " + kind + " at the same time can read and write the same data twice, and "
                 "can get in each other's way."),
        evidence=ev,
        recommendation=(f"Look at the {kind}'s schedules. If it has more than one, keep one. If it has one, make "
                        "it run less often than a run takes, or make the run shorter."),
        alternatives=["Keep the schedules as they are if each run handles different data, and record why."],
        effort="low", risk="low", confidence="medium" if close else "low",
        validation=[f"Open the {kind}'s schedule settings in Fabric and count its schedules.",
                    "After the change, check that its output is still as fresh as the people who use it need."],
        rollback="Put the schedule back as it was.",
        source="schedule analyzer (OE-011)", next_step=_open([w], f"Open the {kind}"),
        affects=[w["item_id"]],
        impact=impact.avoidable([w], ctx.usage, ctx.now, price=ctx.price,
                                partial_reason="Which of the runs are redundant depends on whether the data changed "
                                               "between them, and that isn't measured yet."))


# ---- 5 full loads that could be incremental: a scheduled Copy that reads a whole table every run (OE-024)

QUERY_KEYS = ("sqlReaderQuery", "query", "oracleReaderQuery", "sqlReaderStoredProcedureName")
# database sources whose query is SQL and whose table is read as a table; others (OData, FetchXML, Mongo, Kusto, files) aren't judged
_SQL_SOURCE = re.compile(r"(?i)^(?:AzureSql|SqlServer|SqlMI|AzureSqlMI|AzureSqlDW|SqlDW|DataWarehouse|Warehouse|LakehouseTable|"
                         r"AmazonRdsForSqlServer|AmazonRdsForOracle|Oracle|PostgreSql|AzurePostgreSql|MySql|AzureMySql|"
                         r"MariaDB|Db2|Teradata|Snowflake|AmazonRedshift|Sybase|Informix|Netezza|Greenplum|Vertica|SapHana|"
                         r"Odbc)(?:V2)?Source$")
_SELECT = re.compile(r"(?is)^\s*(?:select|with)\b")
_ROW_LIMIT = re.compile(r"(?i)\b(?:top|limit|fetch\s+(?:first|next)|tablesample|sample)\b")
TABLE_KEYS = ("table", "tableName")
_WHERE = re.compile(r"(?i)\bwhere\b")
_TRUNCATE = re.compile(r"(?i)\b(truncate|delete)\b")


def _whole_read(src: dict[str, Any]) -> str | None:
    """How a Copy source reads a whole table, or None when it filters, uses an expression (often a
    watermark) or isn't a table or query at all (files, APIs: what they read isn't known here)."""
    if "@" in _sig(src):
        return None  # an expression decides what's read at run time
    if not isinstance(src.get("type"), str) or not _SQL_SOURCE.match(src["type"]):
        return None
    queries = [k for k in QUERY_KEYS if src.get(k)]
    if queries:
        if queries[0] == "sqlReaderStoredProcedureName":
            return None  # what a stored procedure reads isn't known from the definition
        q = src[queries[0]]
        if not isinstance(q, str):
            return None
        bare = _SQL_QUOTED.sub("''", _SQL_COMMENT.sub(" ", q))
        if not _SELECT.match(bare) or _WHERE.search(bare) or _ROW_LIMIT.search(bare):
            return None
        return f"its query has no WHERE or row limit: {_SPACE.sub(' ', q.strip())[:120]}"
    tp = ((src.get("datasetSettings") or {}).get("typeProperties") or {})
    table = next((tp[k] for k in TABLE_KEYS if isinstance(tp.get(k), str) and tp[k]), None)
    if table is None:
        return None
    schema = tp.get("schema")
    return f"it reads table {schema + '.' if isinstance(schema, str) and schema else ''}{table} whole"


def full_loads(workloads: list[dict[str, Any]], ctx: Context) -> list[dict[str, Any]]:
    """A pipeline that runs on a schedule with a Copy activity reading a whole database table every run
    (no query, or a SELECT with no WHERE, row limit or expression) from a database source into a table it doesn't overwrite (a Copy
    that overwrites is OE-FULL-REFRESH). Small lookup tables are often loaded whole on purpose, and row
    counts aren't read, so confidence stays low."""
    out = []
    for w in workloads:
        if w["type"] != "DataPipeline" or w["definition"] != "read" or not w["runs"]["read"] or not w["runs"]["scheduled"]:
            continue
        found = []
        for a in _copies(w):
            src, sink = a["type_properties"].get("source"), a["type_properties"].get("sink")
            if not isinstance(src, dict) or not isinstance(sink, dict):
                continue
            if str(sink.get("tableActionOption") or "").lower() == "overwrite":
                continue
            how = _whole_read(src)
            if how:
                found.append((a, how, sink))
        if found:
            out.append(_full_load(w, found, ctx))
    return out


def _full_load(w: dict[str, Any], found: list[tuple[dict[str, Any], str, dict[str, Any]]], ctx: Context) -> dict[str, Any]:
    ev = []
    for a, how, sink in found:
        text = f"Copy activity {a['name']} runs on every scheduled run, and {how}"
        pre = sink.get("preCopyScript")
        if isinstance(pre, str) and _TRUNCATE.search(pre):
            text += ". Its sink empties the table first, so each run reloads every row"
        elif str(sink.get("tableActionOption") or "").lower() == "append" or not sink.get("tableActionOption"):
            text += ". Its sink appends, so check that the table isn't getting the same rows again on every run"
        ev.append(model.evidence("whole_table_read", text, "pipeline definition", activity=a["name"], path=a["path"],
                                 action=sink.get("tableActionOption")))
    ev += _run_evidence([w])
    many = len(found) > 1
    return model.make(
        rule="OE-FULL-LOAD", category="full_refresh", action="optimize_in_place",
        title=f"{w['name']} reads whole tables on every scheduled run",
        artifacts=[model.artifact(w, "change")],
        current=(f"{w['name']} ran {_times(w['runs']['scheduled'])} on a schedule in the last {w['runs']['days']} days, "
                 + (f"and {len(found)} of its Copy activities read a whole table each time." if many else
                    f"and its Copy activity {found[0][0]['name']} reads a whole table each time.")),
        problem="Rows that haven't changed are read from the source and moved again on every run.",
        evidence=ev,
        recommendation=("Copy only what changed since the last run: filter the query on a change column (a modified "
                        "time or an increasing key) and keep the last value as a watermark."),
        alternatives=["Keep the full load if the table is small or has no reliable change column, and record why."],
        effort="medium", risk="medium", confidence="low",
        validation=["Check the source table has a reliable change column, and how many rows it has.",
                    "Run the incremental copy beside the full one and compare the target tables before switching.",
                    "Measure both runs' time and CU to record the real saving."],
        rollback="Put the full-load query back in the Copy activity; a full load rebuilds the table.",
        source="pipeline copy analyzer (OE-024)", next_step=_open([w], "Open the pipeline"),
        affects=[w["item_id"]],
        impact=impact.avoidable([w], ctx.usage, ctx.now, price=ctx.price,
                                partial_reason="How much an incremental copy saves depends on how much of the table "
                                               "changes between runs, and that isn't measured yet."))


ANALYZERS = (duplicate_notebooks, near_duplicate_notebooks, repeated_copies, full_refreshes, notebooks_run_twice,
             slow_code, overlapping_runs, full_loads)
