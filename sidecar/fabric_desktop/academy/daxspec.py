"""How a ``dax_lab`` exercise is laid out and proved real (WR-890 wiring, ACP-08). The engine is daxlab.py;
this module is the exercise side: what problems() checks and what self_test() replays.

Its files sit in ``grading/<id>/dax_lab/`` (the layout WR-891 ships):

    model/<name>.pbip   the lab's Power BI project (PBIR report, TMDL model). dax_lab copies ``model/`` into
                        the learner's own exercise folder, where they open it in Power BI Desktop themselves
                        (KratosForge never launches Desktop, and never opens the shipped copy)
    starter.dax         where the learner starts
    expected.json       {columns, rows, ordered?, ordered_columns?, tolerance?}: the rows the query must
                        return; or, for row-level security, {columns, cases: [{role, user?, rows}], ...}: the
                        query runs once per case as that model role (and test user), and every case must match.
                        Never shown to the learner; grade() says only what differs
    solution.dax        the reference query
    wrong-*.dax         at least two planted wrong queries
    recorded.json       {"<file>.dax": result} for the solution and every wrong query, as Power BI Desktop
                        returned them on a PC (WR-891 records them there). A result is
                        {columns, rows, engine_version, truncated?}, or {cases: [{role, user?, columns, rows,
                        engine_version, truncated?}]} in the same order as expected.json's cases

``prediction: true`` adds choice questions at ``grading/<id>/quiz.json`` for learners without Power BI Desktop.
A pass there is KNOWLEDGE ONLY, never EXTERNAL VERIFIED (quizlab grades it).

CI can't run Power BI Desktop, so ``self_test`` grades the recorded results against ``expected.json``: the
solution's must pass and every wrong query's must fail, and every query must pass daxlab.check_query. A pass
on the learner's PC is EXTERNAL VERIFIED and names the engine (daxlab.verified_label).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import daxlab, quizlab

ADAPTER = daxlab.ADAPTER
CHECKS = daxlab.CHECKS
CLASS = "external_verified"
FOLDER = "dax_lab"
MODEL = "model"
EXPECTED = "expected.json"
RECORDED = "recorded.json"
STARTER_FILE = "starter.dax"
SOLUTION_FILE = "solution.dax"
WRONG_GLOB = "wrong-*.dax"
MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_CASES = 20
MAX_MODEL_FILES = 500
_ANY_GUID = "00000000-0000-0000-0000-000000000000"


def folder(grading: Path) -> Path:
    return grading / FOLDER


def _json(path: Path) -> Any:
    if path.stat().st_size > MAX_JSON_BYTES:
        raise ValueError(f"over {MAX_JSON_BYTES // (1024 * 1024)} MB")
    return json.loads(path.read_text(encoding="utf-8"))


def _scalar(value: Any) -> bool:
    return value is None or isinstance(value, (bool, int, float, str))


def _rows_problems(where: str, rows: Any, width: int) -> list[str]:
    if not isinstance(rows, list) or not all(isinstance(r, list) for r in rows):
        return [f"{where} needs rows, a list of lists"]
    out = [f"{where} row {n} has {len(r)} values for {width} columns" for n, r in enumerate(rows, 1) if len(r) != width]
    if any(not _scalar(v) for r in rows for v in r):
        out.append(f"{where}: every value is null, true or false, a number or text")
    return out


def _case_problems(where: str, case: Any) -> list[str]:
    """A case's role and test user: text daxlab would put in a connection string."""
    if not isinstance(case, dict):
        return [f"{where} isn't an object"]
    try:
        daxlab.connection_string("127.0.0.1", 1, _ANY_GUID, case.get("role"), case.get("user"))
    except daxlab.DaxLabError as exc:
        return [f"{where}: {exc}"]
    return []


def table_problems(where: str, doc: Any) -> list[str]:
    """A result table's shape: named columns, then rows of scalars as long as the columns, or ``cases`` that
    each name a role (and optionally a test user) and hold such rows."""
    if not isinstance(doc, dict):
        return [f"{where} isn't an object"]
    cols = doc.get("columns")
    if not isinstance(cols, list) or not cols or not all(isinstance(c, str) and c.strip() for c in cols):
        return [f"{where} needs columns, a list of names"]
    out: list[str] = []
    if "cases" in doc:
        cases = doc["cases"]
        if "rows" in doc:
            out.append(f"{where} has rows or cases, not both")
        if not isinstance(cases, list) or not 1 <= len(cases) <= MAX_CASES:
            return out + [f"{where}: cases lists 1 to {MAX_CASES} roles to run as"]
        for n, case in enumerate(cases, 1):
            out += _case_problems(f"{where} case {n}", case)
            if isinstance(case, dict):
                out += _rows_problems(f"{where} case {n}", case.get("rows"), len(cols))
    else:
        out += _rows_problems(where, doc.get("rows"), len(cols))
    tol = doc.get("tolerance")
    if tol is not None and (isinstance(tol, bool) or not isinstance(tol, (int, float)) or not 0 <= tol < 1):
        out.append(f"{where}: tolerance is a number from 0 to below 1")
    return out[:5]


def _recorded_problems(name: str, doc: Any, expected: Any) -> list[str]:
    """One query's recorded result, shaped like expected.json: a table, or one table per case, same roles."""
    want = expected.get("cases") if isinstance(expected, dict) else None
    if not isinstance(want, list):
        return table_problems(name, doc)
    got = doc.get("cases") if isinstance(doc, dict) else None
    if not isinstance(got, list) or len(got) != len(want):
        return [f"{name} needs cases, one result for each of expected.json's {len(want)}"]
    out: list[str] = []
    for n, (g, w) in enumerate(zip(got, want, strict=True), 1):
        if not isinstance(g, dict) or not isinstance(w, dict):
            out.append(f"{name} case {n} isn't an object")
        elif (g.get("role"), g.get("user")) != (w.get("role"), w.get("user")):
            out.append(f"{name} case {n} ran as another role or user than expected.json's case {n}")
        else:
            out += table_problems(f"{name} case {n}", {k: v for k, v in g.items() if k not in ("role", "user")})
    return out[:5]


def lab_path(dax: Path) -> Path:
    """The lab's ``.pbip``: the one in ``model/``, with nothing in that folder reached through a link.
    Raises ValueError, in words."""
    model = dax / MODEL
    if dax.is_symlink():
        raise ValueError(f"{FOLDER}/ is a folder, not a link")
    if model.is_symlink() or not model.is_dir():
        raise ValueError(f"needs the lab's Power BI project at {FOLDER}/{MODEL}/")
    files = []
    for n, p in enumerate(model.rglob("*")):
        if n >= MAX_MODEL_FILES:
            raise ValueError(f"{FOLDER}/{MODEL}/ holds over {MAX_MODEL_FILES} files")
        if p.is_symlink():
            raise ValueError(f"{FOLDER}/{MODEL}/ reaches {p.relative_to(model).as_posix()} through a link")
        files.append(p)
    pbip = [p for p in files if p.parent == model and p.suffix.lower() == ".pbip" and p.is_file()]
    if len(pbip) != 1:
        raise ValueError(f"{FOLDER}/{MODEL}/ holds one .pbip, not {len(pbip)}")
    return pbip[0]


def problems(eid: str, grading: Path, ex: dict[str, Any], root: Path) -> list[str]:
    out: list[str] = []
    dax = folder(grading)
    where = f"grading/{eid}/{FOLDER}"
    lab: Path | None = None
    try:
        lab = lab_path(dax)
    except ValueError as exc:
        out.append(f"{eid}: {exc}")
    if ex.get("class") != CLASS:
        out.append(f"{eid}: a dax_lab exercise is EXTERNAL VERIFIED")
    if [c for c in ex.get("validation") or [] if not isinstance(c, dict) or c.get("kind") not in CHECKS]:
        out.append(f"{eid}: a dax_lab exercise checks result_matches only")
    if "reload_after" in ex and not isinstance(ex["reload_after"], bool):
        out.append(f"{eid}: reload_after is true or false")
    if not (dax / STARTER_FILE).is_file():
        out.append(f"{eid}: needs the learner's starting query at {where}/{STARTER_FILE}")
    expected: Any = None
    try:
        expected = _json(dax / EXPECTED)
        out += [f"{eid}: {where}/{p}" for p in table_problems(EXPECTED, expected)]
    except (OSError, ValueError) as exc:
        out.append(f"{eid}: needs the expected rows at {where}/{EXPECTED} ({str(exc)[:120]})")
    if lab is not None and isinstance(expected, dict) and isinstance(expected.get("cases"), list):
        roles = daxlab.lab_roles(lab)
        for n, case in enumerate(expected["cases"], 1):
            if isinstance(case, dict) and isinstance(case.get("role"), str) and case["role"] not in roles:
                out.append(f"{eid}: {EXPECTED} case {n} runs as role {case['role']!r}, which the lab model doesn't define")
    queries = [dax / SOLUTION_FILE] + sorted(dax.glob(WRONG_GLOB)) if dax.is_dir() else []
    if not (dax / SOLUTION_FILE).is_file():
        out.append(f"{eid}: needs a reference query at {where}/{SOLUTION_FILE}")
    if len([q for q in queries if q.name != SOLUTION_FILE]) < 2:
        out.append(f"{eid}: needs at least two planted wrong queries ({where}/{WRONG_GLOB}) that validation must fail")
    for q in queries:
        if q.is_file():
            try:
                daxlab.check_query(q.read_text(encoding="utf-8"))
            except daxlab.DaxLabError as exc:
                out.append(f"{eid}: {where}/{q.name} isn't a DAX query daxlab would run: {exc}")
    try:
        recorded = _json(dax / RECORDED)
    except (OSError, ValueError):
        recorded = None
        out.append(f"{eid}: needs {where}/{RECORDED}: each query's result as Power BI Desktop returned it")
    if isinstance(recorded, dict):
        for q in queries:
            if q.is_file() and q.name not in recorded:
                out.append(f"{eid}: {RECORDED} has no result for {q.name}")
            elif q.is_file():
                out += [f"{eid}: {RECORDED} {p}" for p in _recorded_problems(q.name, recorded[q.name], expected)]
    elif recorded is not None:
        out.append(f"{eid}: {RECORDED} maps each query file to its result")
    if ex.get("prediction") is not None:
        if ex["prediction"] is not True:
            out.append(f"{eid}: prediction is true, with the questions at grading/{eid}/{quizlab.QUIZ_FILE}")
        else:
            out += quizlab.problems(eid, grading, {**ex, "validation": []}, root)
    return out


def _result(doc: dict[str, Any]) -> daxlab.QueryResult:
    return daxlab.QueryResult([str(c) for c in doc["columns"]], [list(r) for r in doc["rows"]],
                              str(doc.get("engine_version") or "unknown"), bool(doc.get("truncated")))


def grade(runs: list[daxlab.QueryResult], expected: dict[str, Any]) -> dict[str, Any]:
    """``result_matches`` over one run, or over one run per case (in expected.json's order): every case must
    match. Says which case differs, by role and user, never the expected rows."""
    cases = expected.get("cases")
    if cases is None:
        if len(runs) != 1:
            return {"kind": "result_matches", "passed": False, "detail": f"Expected one run, got {len(runs)}."}
        return daxlab.grade(runs[0], expected)
    if len(runs) != len(cases):
        return {"kind": "result_matches", "passed": False,
                "detail": f"Expected {len(cases)} runs, one per role, got {len(runs)}."}
    base = {k: v for k, v in expected.items() if k != "cases"}
    for case, got in zip(cases, runs, strict=True):
        r = daxlab.grade(got, {**base, "rows": case["rows"]})
        if not r["passed"]:
            who = case["role"] + (f" as {case['user']}" if case.get("user") else "")
            return {**r, "detail": f"Run as {who}: {r['detail']}"}
    return {"kind": "result_matches", "passed": True, "detail": f"All {len(cases)} roles' results match."}


def _grade(doc: dict[str, Any], expected: dict[str, Any], ex: dict[str, Any]) -> dict[str, Any]:
    runs = [_result(c) for c in doc["cases"]] if "cases" in expected else [_result(doc)]
    results = [grade(runs, expected) for _ in ex.get("validation") or [{"kind": "result_matches"}]]
    return {"passed": bool(results) and all(r["passed"] for r in results), "results": results}


def self_test(grading: Path, ex: dict[str, Any]) -> dict[str, Any]:
    """The recorded solution result must pass and every recorded wrong result fail (see the module docstring)."""
    dax = folder(grading)
    expected = _json(dax / EXPECTED)
    recorded = _json(dax / RECORDED)
    return {"solution": _grade(recorded[SOLUTION_FILE], expected, ex),
            "wrong": {p.name: _grade(recorded[p.name], expected, ex) for p in sorted(dax.glob(WRONG_GLOB))}}


def completes(result: dict[str, Any], runs: list[daxlab.QueryResult]) -> bool:
    """Whether a Check is an EXTERNAL VERIFIED pass: every result_matches passed, and no run was cut short."""
    return bool(runs and not any(q.truncated for q in runs) and result.get("results")
                and all(r.get("passed") and r.get("kind") == "result_matches" for r in result["results"]))
