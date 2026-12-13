"""How a ``dax_lab`` exercise is laid out and proved real (WR-890 wiring, ACP-08). The engine is daxlab.py;
this module is the exercise side: what problems() checks and what self_test() replays.

An exercise names its lab project with ``lab``: a ``.pbip`` path under ``packs/<pack>/labs/`` that the
learner opens in Power BI Desktop themselves (KratosForge never launches Desktop). Its grading folder holds:

    expected.json   {columns, rows, ordered?, ordered_columns?, tolerance?}: the rows the query must return.
                    Never shown to the learner; daxlab.grade says only what differs
    solution.dax    the reference query
    wrong-*.dax     at least two planted wrong queries
    recorded.json   {"<file>.dax": {columns, rows, engine_version, truncated?}} for the solution and every
                    wrong query, as Power BI Desktop returned them on a PC (WR-891 records them there)
    quiz.json       with ``prediction: true``: choice questions for learners without Power BI Desktop. A pass
                    there is KNOWLEDGE ONLY, never EXTERNAL VERIFIED (quizlab grades it)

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
LABS = "labs"
EXPECTED = "expected.json"
RECORDED = "recorded.json"
SOLUTION_FILE = "solution.dax"
WRONG_GLOB = "wrong-*.dax"
MAX_JSON_BYTES = 4 * 1024 * 1024


def _json(path: Path) -> Any:
    if path.stat().st_size > MAX_JSON_BYTES:
        raise ValueError(f"over {MAX_JSON_BYTES // (1024 * 1024)} MB")
    return json.loads(path.read_text(encoding="utf-8"))


def _scalar(value: Any) -> bool:
    return value is None or isinstance(value, (bool, int, float, str))


def table_problems(where: str, doc: Any, columns_key: str = "columns") -> list[str]:
    """A result table's shape: named columns, and rows of scalars, each as long as the columns."""
    if not isinstance(doc, dict):
        return [f"{where} isn't an object"]
    cols, rows = doc.get(columns_key), doc.get("rows")
    if not isinstance(cols, list) or not cols or not all(isinstance(c, str) and c.strip() for c in cols):
        return [f"{where} needs columns, a list of names"]
    if not isinstance(rows, list) or not all(isinstance(r, list) for r in rows):
        return [f"{where} needs rows, a list of lists"]
    out = [f"{where} row {n} has {len(r)} values for {len(cols)} columns" for n, r in enumerate(rows, 1) if len(r) != len(cols)]
    if any(not _scalar(v) for r in rows for v in r):
        out.append(f"{where}: every value is null, true or false, a number or text")
    tol = doc.get("tolerance")
    if tol is not None and (isinstance(tol, bool) or not isinstance(tol, (int, float)) or not 0 <= tol < 1):
        out.append(f"{where}: tolerance is a number from 0 to below 1")
    return out[:5]


def lab_path(pack_folder: Path, rel: Any) -> Path:
    """The exercise's lab project: a ``.pbip`` file under the pack's labs folder, reached without a link.
    Raises ValueError, in words."""
    text = str(rel or "").replace("\\", "/")
    parts = [p for p in text.split("/") if p]
    if not text.endswith(".pbip") or text.startswith("/") or not parts or any(p in (".", "..") for p in parts):
        raise ValueError(f"lab {rel!r} is a .pbip path under {LABS}/, such as E89/Sales.pbip")
    base = pack_folder / LABS
    path = base.joinpath(*parts)
    step = base
    for p in [None, *parts]:
        step = step if p is None else step / p
        if step.is_symlink():
            raise ValueError(f"lab {rel!r} goes through a link")
    if not path.is_file():
        raise ValueError(f"lab {rel} is missing")
    if base.resolve() not in path.resolve().parents:
        raise ValueError(f"lab {rel!r} is outside {LABS}/")
    return path


def problems(eid: str, pack_folder: Path, grading: Path, ex: dict[str, Any], root: Path) -> list[str]:
    out: list[str] = []
    try:
        lab_path(pack_folder, ex.get("lab"))
    except ValueError as exc:
        out.append(f"{eid}: {exc}")
    if ex.get("class") != CLASS:
        out.append(f"{eid}: a dax_lab exercise is EXTERNAL VERIFIED")
    if [c for c in ex.get("validation") or [] if c.get("kind") not in CHECKS]:
        out.append(f"{eid}: a dax_lab exercise checks result_matches only")
    if "reload_after" in ex and not isinstance(ex["reload_after"], bool):
        out.append(f"{eid}: reload_after is true or false")
    try:
        out += [f"{eid}: grading/{eid}/{p}" for p in table_problems(EXPECTED, _json(grading / EXPECTED))]
    except (OSError, ValueError) as exc:
        out.append(f"{eid}: needs the expected rows at grading/{eid}/{EXPECTED} ({str(exc)[:120]})")
    queries = [grading / SOLUTION_FILE] + sorted(grading.glob(WRONG_GLOB)) if grading.is_dir() else []
    if not (grading / SOLUTION_FILE).is_file():
        out.append(f"{eid}: needs a reference query at grading/{eid}/{SOLUTION_FILE}")
    if len([q for q in queries if q.name != SOLUTION_FILE]) < 2:
        out.append(f"{eid}: needs at least two planted wrong queries (grading/{eid}/{WRONG_GLOB}) that validation must fail")
    for q in queries:
        if q.is_file():
            try:
                daxlab.check_query(q.read_text(encoding="utf-8"))
            except daxlab.DaxLabError as exc:
                out.append(f"{eid}: grading/{eid}/{q.name} isn't a DAX query daxlab would run: {exc}")
    try:
        recorded = _json(grading / RECORDED)
    except (OSError, ValueError):
        recorded = None
        out.append(f"{eid}: needs grading/{eid}/{RECORDED}: each query's result as Power BI Desktop returned it")
    if isinstance(recorded, dict):
        for q in queries:
            if q.is_file() and q.name not in recorded:
                out.append(f"{eid}: {RECORDED} has no result for {q.name}")
            elif q.is_file():
                out += [f"{eid}: {RECORDED} {p}" for p in table_problems(q.name, recorded[q.name])]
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


def _grade(doc: dict[str, Any], expected: dict[str, Any], ex: dict[str, Any]) -> dict[str, Any]:
    results = [daxlab.grade(_result(doc), expected) for _ in ex.get("validation") or [{"kind": "result_matches"}]]
    return {"passed": bool(results) and all(r["passed"] for r in results), "results": results}


def self_test(grading: Path, ex: dict[str, Any]) -> dict[str, Any]:
    """The recorded solution result must pass and every recorded wrong result fail (see the module docstring)."""
    expected = _json(grading / EXPECTED)
    recorded = _json(grading / RECORDED)
    return {"solution": _grade(recorded[SOLUTION_FILE], expected, ex),
            "wrong": {p.name: _grade(recorded[p.name], expected, ex) for p in sorted(grading.glob(WRONG_GLOB))}}


def completes(result: dict[str, Any], query: daxlab.QueryResult | None) -> bool:
    """Whether a Check is an EXTERNAL VERIFIED pass: every result_matches passed on a result that wasn't cut short."""
    return bool(query is not None and not query.truncated and result.get("results")
                and all(r.get("passed") and r.get("kind") == "result_matches" for r in result["results"]))
