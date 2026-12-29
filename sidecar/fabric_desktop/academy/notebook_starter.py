"""An Academy exercise as a notebook (Forge Blocks WR-854, Preview): Open in notebook, then Check my work.

Only SQL exercises that run in DuckDB on this PC (``duckdb_lab``) open in a notebook for now. The
notebook gets three cells:

1. Markdown: the exercise's title, scenario, task, and what Check my work does and doesn't prove.
2. Code: the exercise's sample data, made in an in-memory DuckDB connection (``con``) in the notebook.
3. Code: ``answer = <the starter SQL as a string>``, then run on ``con`` with the last statement's rows shown as a Polars frame.

Check my work reads the ``answer`` text back from the third cell's source (parsed, never run) and grades
it with the exercise's own validation (lab.validate), on a fresh copy of the exercise's data, exactly as
the Academy page does. Nothing here reads or changes a pack, a grader or a reference solution.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from ..forge_blocks.render import py_string
from . import exercises

ADAPTERS = ("duckdb_lab",)
ANSWER = "answer"
MAX_SOURCE = 1024 * 1024
MAX_PARSED = 2 * 1024 * 1024  # bytes parsed in all, so a notebook of big data cells can't hold the engine
_SETS_ANSWER = re.compile(rf"^[ \t]*{ANSWER}[ \t]*=", re.M)  # [ \t], not \s: \s runs across newlines (quadratic)


def supported(ex: dict[str, Any]) -> bool:
    return ex.get("adapter") in ADAPTERS and bool(ex.get("starter"))


def cells(pack_id: str, exercise_id: str) -> list[dict[str, Any]]:
    """The notebook's cells for an exercise; ValueError for one that doesn't open in a notebook yet."""
    ex = exercises.get(pack_id, exercise_id)
    if not supported(ex):
        raise ValueError(f"{ex['id']} opens on the Academy page only, because notebooks take only DuckDB SQL exercises for now.")
    setup = exercises.file_text(pack_id, exercise_id, ex["setup"]) if ex.get("setup") else ""
    starter = exercises.file_text(pack_id, exercise_id, ex["starter"])
    verifies = "".join(f"- {v}\n" for v in ex.get("verifies") or [])
    not_verified = "".join(f"- {v}\n" for v in ex.get("does_not_verify") or [])
    intro = (f"# {ex['id']} {ex['title']}\n\n{ex['scenario']}\n\n**Your task:** {ex['objective_text']}\n\n"
             "Write your SQL in the `answer` cell below and run it. When it looks right, choose **Check my work**. "
             "It grades the SQL in `answer` on a fresh copy of this exercise's data.\n\n"
             f"**Check my work proves**\n\n{verifies}\n**It doesn't prove**\n\n{not_verified}")
    data = ("# This exercise's sample data, made up, in DuckDB on this PC. Check my work uses its own fresh copy.\n"
            "import duckdb\nimport polars as pl\n\ncon = duckdb.connect()\n"
            f"con.execute({py_string(setup)})\n" if setup else
            "import duckdb\nimport polars as pl\n\ncon = duckdb.connect()\n")
    answer = (f"# Your answer. Check my work grades the SQL in `{ANSWER}`.\n"
              f"{ANSWER} = {py_string(starter.rstrip() + chr(10))}\n\n"
              f"con.execute({ANSWER})\n"
              "# The last statement's rows:\n"
              "pl.DataFrame(con.fetchall(), schema=[d[0] for d in con.description or []], orient=\"row\")\n")
    return [{"type": "markdown", "source": intro},
            {"type": "code", "source": data, "meta": {"frozen": True, "title": "Sample data"}},
            {"type": "code", "source": answer, "meta": {"title": "Your answer"}}]


def answer_from(sources: list[str]) -> str:
    """The text assigned to ``answer`` in the notebook's cells (the last assignment wins), read by parsing:
    nothing in the notebook is run. ValueError when no cell sets it to plain text."""
    found = None
    budget = MAX_PARSED
    for source in sources[:500]:
        if not isinstance(source, str) or len(source) > MAX_SOURCE or not _SETS_ANSWER.search(source):
            continue  # only cells that set answer are parsed
        budget -= len(source)
        if budget < 0:
            break
        try:
            tree = ast.parse(source)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            continue
        for node in tree.body:
            if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                    and node.targets[0].id == ANSWER and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)):
                found = node.value.value
    if found is None:
        raise ValueError(f"Check my work reads the SQL in `{ANSWER} = \"\"\"...\"\"\"`. Put your SQL there as plain text.")
    return found
