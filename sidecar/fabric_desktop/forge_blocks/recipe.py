"""Forge Block recipes: several configured blocks, in order, composed into one notebook (WR-859).

A recipe is plain JSON (``kratosforge/forge-recipe@1``)::

    {"schema": "kratosforge/forge-recipe@1", "name": "Clean customers", "engine": "polars",
     "inputs": ["customers"],
     "steps": [{"block": "cleansing.standardize_text", "config": {"source": "customers", ...}},
               {"block": "quality.required_fields", "config": {"source": "clean_df", ...}}]}

``compose`` checks every step with the block's own ``configure`` (so nothing is written from a setting that
hasn't passed), then checks the data flow: each DataFrame a step reads must be one of the recipe's
``inputs`` or made by an earlier step. Every problem is listed by step; a recipe with any problem
produces no notebook. The notebook is the blocks' own generated cells, in order, after one Markdown
cell that says what the recipe does and what it needs. Nothing runs and nothing reaches a platform.
"""

from __future__ import annotations

from typing import Any

from . import ENGINES, MAX_TEXT, _name_steps, configure, generate, get
from . import render as _render

SCHEMA = "kratosforge/forge-recipe@1"
MAX_STEPS = 50
MAX_INPUTS = 50
_KEYS = {"schema", "name", "description", "engine", "inputs", "steps"}
_STEP_KEYS = {"block", "config", "note"}


class RecipeError(ValueError):
    """A recipe that can't be composed; ``problems`` maps "recipe" or "step N" to what's wrong."""

    def __init__(self, problems: dict[str, list[str]]) -> None:
        self.problems = problems
        super().__init__("; ".join(f"{where}: {' '.join(what)}" for where, what in problems.items()))


def _text(value: Any, what: str, required: bool = True) -> list[str]:
    if value is None and not required:
        return []
    if not isinstance(value, str) or (required and not value.strip()):
        return [f"{what} must be text."]
    if len(value) > MAX_TEXT * 8:
        return [f"{what} is too long."]
    return []


def _shape(recipe: Any) -> dict[str, list[str]]:
    """Problems with the recipe's own fields, before any block is looked at."""
    if not isinstance(recipe, dict):
        return {"recipe": ["A recipe must be a JSON object."]}
    out: list[str] = []
    if recipe.get("schema") != SCHEMA:
        out.append(f"schema must be {SCHEMA}.")
    unknown = sorted(set(recipe) - _KEYS)
    if unknown:
        out.append(f"Unknown field: {', '.join(map(str, unknown))}.")
    out += _text(recipe.get("name"), "name")
    out += _text(recipe.get("description"), "description", required=False)
    if recipe.get("engine") not in ENGINES:
        out.append(f"engine must be one of {', '.join(ENGINES)}.")
    inputs = recipe.get("inputs", [])
    if not isinstance(inputs, list) or len(inputs) > MAX_INPUTS or not all(
            isinstance(n, str) and _render.PY_IDENT.fullmatch(n) for n in inputs):
        out.append(f"inputs must be a list of up to {MAX_INPUTS} Python names (the DataFrames the notebook starts from).")
    steps = recipe.get("steps")
    if not isinstance(steps, list) or not steps:
        out.append("steps must be a list with at least one step.")
    elif len(steps) > MAX_STEPS:
        out.append(f"A recipe holds at most {MAX_STEPS} steps. Split it into two recipes.")
    return {"recipe": out} if out else {}


def check(recipe: Any) -> tuple[list[dict[str, Any]], dict[str, list[str]], list[str]]:
    """(each step's full configuration, problems by "recipe" or "step N", warnings). Problems are empty
    only for a recipe ``compose`` will turn into a notebook."""
    problems = _shape(recipe)
    if problems:
        return [], problems, []
    engine = recipe["engine"]
    known = set(recipe.get("inputs", []))
    made_by: dict[str, int] = {}
    not_frame: dict[str, int] = {}  # DataFrame names a later step's other kind of result replaced
    configs: list[dict[str, Any]] = []
    warnings: list[str] = []
    for i, step in enumerate(recipe["steps"], start=1):
        where = f"step {i}"
        if not isinstance(step, dict) or not isinstance(step.get("block"), str):
            problems[where] = ["A step needs a block id and a config object."]
            configs.append({})
            continue
        unknown = sorted(set(step) - _STEP_KEYS)
        errs = [f"Unknown field: {', '.join(map(str, unknown))}."] if unknown else []
        errs += _text(step.get("note"), "note", required=False)
        try:
            block = get(step["block"])
        except KeyError as exc:
            problems[where] = errs + [str(exc.args[0])]
            configs.append({})
            continue
        if engine not in block.templates:
            errs.append(f"{block.data['name']} has no {ENGINES[engine]} version. "
                        "Pick another engine, or use another block for this step.")
        full, cfg_errors = configure(block.id, step.get("config", {}))
        errs += [f"{k or 'settings'}: {' '.join(v)}" for k, v in cfg_errors.items()]
        configs.append(full)
        if not cfg_errors:
            for inp in block.data.get("inputs", []):
                name = full.get(inp["name"])
                if inp.get("kind") == "dataframe" and isinstance(name, str) and name in not_frame:
                    errs.append(f"It reads {name}, but step {not_frame[name]} put a result that isn't a DataFrame "
                                f"in that name. Give step {not_frame[name]}'s output another name.")
                elif inp.get("kind") == "dataframe" and isinstance(name, str) and name not in known:
                    errs.append(f"It reads {name}, which no earlier step makes and the recipe's inputs don't list. "
                                "Add it to inputs, or read what an earlier step makes.")
            for out in block.data.get("outputs", []):
                name = full.get(out["name"])
                if not isinstance(name, str):
                    continue
                if name in made_by:
                    warnings.append(f"Step {i} replaces {name}, which step {made_by[name]} made. Give its output another name.")
                elif name in recipe.get("inputs", []):
                    warnings.append(f"Step {i} replaces the input {name}. Give its output another name.")
                made_by[name] = i
                if out.get("kind") == "dataframe":
                    known.add(name)
                    not_frame.pop(name, None)
                elif name in known:
                    known.discard(name)
                    not_frame[name] = i
        if errs:
            problems[where] = errs
    return configs, problems, warnings


def _clobbers(recipe: dict[str, Any], generated: list[dict[str, Any]]) -> tuple[dict[str, list[str]], list[str]]:
    """(problems, warnings) for steps whose code binds, for its own work, a DataFrame name that the recipe's
    inputs or an earlier step's result hold. When a later step reads that name it would get the scratch
    value, so that is a problem. Otherwise it is a warning, since cells you add later would see it too."""
    made: dict[str, str] = {n: "the recipe's input" for n in recipe.get("inputs", [])}
    read_at: dict[str, list[int]] = {}
    for i, g in enumerate(generated, start=1):
        for inp in get(g["block"]).data.get("inputs", []):
            name = g["config"].get(inp["name"])
            if inp.get("kind") == "dataframe" and isinstance(name, str):
                read_at.setdefault(name, []).append(i)
    problems: dict[str, list[str]] = {}
    warnings: list[str] = []
    for i, g in enumerate(generated, start=1):
        block = get(g["block"])
        results = {g["config"].get(o["name"]) for o in block.data.get("outputs", [])}
        code = "\n".join(c["source"] for c in g["cells"] if c["type"] == "code")
        try:
            steps, _ = _name_steps(code)
        except SyntaxError:
            continue  # the block tests catch code that doesn't parse
        own = set().union(*(w for _, w, _ in steps)) - results
        for name in sorted(own & set(made)):
            later = [j for j in read_at.get(name, []) if j > i]
            if later:
                problems.setdefault(f"step {i}", []).append(
                    f"Its code uses the name {name} for its own work, so step {later[0]} would read the wrong "
                    f"{name}. Give {made[name]} {name} another name.")
            else:
                warnings.append(f"Step {i}'s code uses the name {name} for its own work, so after it {name} "
                                f"no longer holds {made[name]}.")
        for o in block.data.get("outputs", []):
            name = g["config"].get(o["name"])
            if isinstance(name, str):
                made[name] = f"step {i}'s result"
    return problems, warnings


def compose(recipe: Any) -> dict[str, Any]:
    """The notebook for a recipe: {"name", "engine", "cells", "steps", "dependencies", "warnings"}.
    Raises RecipeError listing every problem; no cells are written from a recipe with any."""
    configs, problems, warnings = check(recipe)
    if problems:
        raise RecipeError(problems)
    engine = recipe["engine"]
    generated = [generate(s["block"], c, engine) for s, c in zip(recipe["steps"], configs, strict=True)]
    clobbered, more = _clobbers(recipe, generated)
    if clobbered:
        raise RecipeError(clobbered)
    warnings += more
    dependencies = sorted({d for g in generated for d in g["dependencies"]})
    lines = [f"# {recipe['name']}", ""]
    if recipe.get("description"):
        lines += [recipe["description"], ""]
    lines += [f"**Engine:** {ENGINES[engine]}. **Needs:** {', '.join(dependencies) or 'nothing extra'}."]
    if recipe.get("inputs"):
        lines += ["", "**Starts from:** " + ", ".join(f"`{n}`" for n in recipe["inputs"])
                  + ". Load these DataFrames in a cell above the first step."]
    lines += ["", "**Steps:**", ""]
    for i, (step, g) in enumerate(zip(recipe["steps"], generated, strict=True), start=1):
        note = f": {step['note']}" if step.get("note") else ""
        lines.append(f"{i}. {get(g['block']).data['name']} (`{g['block']}` {g['version']}){note}")
    lines += ["", "Each step's code is ordinary code for its engine: edit it freely. Nothing has run yet."]
    cells: list[dict[str, Any]] = [{"type": "markdown", "source": "\n".join(lines) + "\n", "meta": {}}]
    for g in generated:
        cells += g["cells"]
    return {"name": recipe["name"], "engine": engine, "cells": cells, "dependencies": dependencies, "warnings": warnings,
            "steps": [{"block": g["block"], "version": g["version"], "config": g["config"],
                       "compatibility": g["compatibility"]} for g in generated]}


def from_notebook(cells: list[dict[str, Any]], name: str, engine: str | None = None) -> dict[str, Any]:
    """A recipe read back from a notebook's block cells (their marker lines), in order. Cells that weren't
    written by a block are left out; their configurations are only checked again when composed."""
    from . import read_marker
    steps, engines = [], []
    for c in cells:
        if not isinstance(c, dict) or c.get("type") != "code" or not isinstance(c.get("source"), str):
            continue
        m = read_marker(c["source"])
        if m:
            steps.append({"block": m["id"], "config": m["config"]})
            engines.append(m["engine"])
    if not steps:
        raise ValueError("This notebook has no cells written by a Forge Block. Open a notebook made with Forge Blocks.")
    chosen = engine or engines[0]
    return {"schema": SCHEMA, "name": name, "engine": chosen, "steps": steps}


__all__ = ["MAX_STEPS", "SCHEMA", "RecipeError", "check", "compose", "from_notebook"]
