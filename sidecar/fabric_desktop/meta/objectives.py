"""Reliability objectives: how often a table's runs must succeed, declared in its own file.

    [objectives]
    criticality = "high"      # critical, high, standard or low; sets the defaults below
    success_rate = 95         # percent of the last `runs` runs that must succeed
    runs = 20                 # how many recent runs count
    envs = ["prod"]           # where it applies; Test and Prod when left out

Defaults by criticality: critical 99 %, high 95 %, standard 90 %, low none. An entity with no
``[objectives]`` and no criticality has no success objective; its freshness promise (if any) is
its only objective. The run log is the evidence, as for freshness.
"""

from __future__ import annotations

import json
import re
import tomllib
from typing import Any

CRITICALITY = ("critical", "high", "standard", "low")
DEFAULT_RATE = {"critical": 99.0, "high": 95.0, "standard": 90.0, "low": None}
DEFAULT_RUNS = 20
DEFAULT_ENVS = ["test", "prod"]
MIN_RUNS = 5  # fewer runs than this say nothing about a rate
_KEYS = {"criticality", "success_rate", "runs", "envs"}


def objective(spec: dict[str, Any], criticality: str | None = None) -> dict[str, Any] | None:
    """The success objective an entity declares, or one from ``criticality`` (assigned elsewhere)."""
    declared = spec.get("objectives")
    o = declared if isinstance(declared, dict) else {}
    crit = o.get("criticality") or criticality
    rate = o.get("success_rate", DEFAULT_RATE.get(crit) if crit else None)
    if rate is None:
        return None
    return {"criticality": crit, "success_rate": float(rate), "runs": int(o.get("runs") or DEFAULT_RUNS),
            "envs": list(o.get("envs") or DEFAULT_ENVS),
            "source": "entity file" if "success_rate" in o or "criticality" in o else "criticality"}


def problems(name: str, spec: dict[str, Any], environments: tuple[str, ...]) -> list[str]:
    o = spec.get("objectives")
    if o is None:
        return []
    if not isinstance(o, dict):
        return [f'{name}: [objectives] must be a table, like criticality = "high"']
    errors = []
    unknown = set(o) - _KEYS
    if unknown:
        errors.append(f"{name}: [objectives] doesn't know {', '.join(sorted(unknown))} "
                      f"(use {', '.join(sorted(_KEYS))})")
    if "criticality" in o and o["criticality"] not in CRITICALITY:
        errors.append(f"{name}: objectives criticality must be one of {', '.join(CRITICALITY)}")
    rate = o.get("success_rate")
    if rate is not None and (isinstance(rate, bool) or not isinstance(rate, (int, float)) or not 0 < rate <= 100):
        errors.append(f"{name}: objectives success_rate is a percent above 0, up to 100")
    runs = o.get("runs")
    if runs is not None and (isinstance(runs, bool) or not isinstance(runs, int) or runs < MIN_RUNS):
        errors.append(f"{name}: objectives runs must be a whole number of at least {MIN_RUNS}")
    envs = o.get("envs")
    if envs is not None and (not isinstance(envs, list) or not envs or any(x not in environments for x in envs)):
        errors.append(f"{name}: objectives envs must list some of {', '.join(environments)}")
    return errors


def success(obj: dict[str, Any], runs: list[dict[str, Any]]) -> dict[str, Any]:
    """How one table stands against its success objective. ``runs`` are newest first; skipped runs
    and runs still going don't count."""
    counted = [r for r in runs if r.get("status") in ("ok", "failed", "needs_decision")][:obj["runs"]]
    ok = sum(1 for r in counted if r.get("status") == "ok")
    rate = round(100.0 * ok / len(counted), 1) if counted else None
    if len(counted) < min(MIN_RUNS, obj["runs"]):
        status = "not_enough"
    else:
        status = "met" if rate is not None and rate >= obj["success_rate"] else "breached"
    return {"status": status, "rate": rate, "counted": len(counted), "ok": ok, "target": obj["success_rate"],
            "window": obj["runs"], "expected": f"{obj['success_rate']:g} % of the last {obj['runs']} runs succeed"}


_OBJECTIVES_HEADER = re.compile(r"^\s*\[\s*objectives\s*\]\s*(#.*)?$")
_ANY_HEADER = re.compile(r"^\s*\[")
_CRITICALITY_LINE = re.compile(r"^\s*criticality\s*=")
_COMMENT_AFTER_VALUE = re.compile(r"\s*criticality\s*=\s*(?:\"[^\"\\\\]*\"|'[^']*')(\s*#.*)")


def with_criticality(text: str, criticality: str) -> str:
    """The entity file ``text`` with ``[objectives] criticality`` set to ``criticality`` and every other line as
    it was (WR-455, "Declare in the project"): the line replaced where the [objectives] table has one, added
    under its header where it hasn't, or a new [objectives] table at the end. ValueError when the value isn't
    one of CRITICALITY, or the file sets objectives in a way that can't be changed line by line (an inline
    table, dotted keys, a value over several lines): then nothing is changed."""
    if criticality not in CRITICALITY:
        raise ValueError(f"criticality is one of {', '.join(CRITICALITY)}")
    try:
        before = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        before = None
    if before is None or text.startswith("\ufeff"):
        raise ValueError("Criticality wasn't declared, because the entity file can't be read as TOML. Fix the "
                         "file, then declare it again.")
    newline = "\r\n" if "\r\n" in text else "\n"  # keep the file's own line ending, so Git shows one line changed
    lines = text.splitlines()
    line = f"criticality = {json.dumps(criticality)}"
    head = next((i for i, x in enumerate(lines) if _OBJECTIVES_HEADER.fullmatch(x)), None)
    if head is None:
        out_lines = [*lines, *([""] if lines and lines[-1].strip() else []), "[objectives]", line]
    else:
        end = next((i for i in range(head + 1, len(lines)) if _ANY_HEADER.match(lines[i])), len(lines))
        at = next((i for i in range(head + 1, end) if _CRITICALITY_LINE.match(lines[i])), None)
        out_lines = list(lines)
        if at is None:
            out_lines.insert(head + 1, line)
        else:
            kept = _COMMENT_AFTER_VALUE.fullmatch(lines[at])
            out_lines[at] = line + (kept.group(1) if kept else "")  # a comment after the old value stays
    out = newline.join(out_lines) + newline
    want = dict(before)
    objectives = want.get("objectives")
    want["objectives"] = {**(objectives if isinstance(objectives, dict) else {}), "criticality": criticality}
    try:
        after = tomllib.loads(out)
    except tomllib.TOMLDecodeError:
        after = None
    if after != want:
        raise ValueError("Criticality wasn't declared, because the entity file sets its objectives in a way "
                         "KratosForge can't change line by line. Add criticality = \"" + criticality + "\" under "
                         "[objectives] in the file yourself, then save it.")
    return out
