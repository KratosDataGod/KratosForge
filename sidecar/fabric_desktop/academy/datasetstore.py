"""Academy practice datasets on this PC (ACP-07 WR-759, board 12): datagen.py's synthetic business data, made into
one DuckDB file the learner owns, ``<root>/academy/datasets/practice.duckdb``, one schema per industry, with each
industry's manifest beside it (``<industry>.json``) so the screen can show what was made without opening the
database.

Exercises keep their own data: nothing here touches an exercise's workspace. Every input is type-checked before
DuckDB is opened (industry a known name, scale S, M, L or a whole number in datagen's range, seed a whole number),
and a manifest read back is checked field by field; one that doesn't pass reads as not made. Nothing is downloaded
and no network is used.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import duckdb

from .. import jsonfile
from . import datagen

_log = logging.getLogger(__name__)

DB_NAME = "practice.duckdb"
MAX_SEED = 2**31 - 1
_US = {"enrolment": "enrollment"}       # the generator's words, as the screen spells them


def folder(root: Path) -> Path:
    return Path(root) / "academy" / "datasets"


def database(root: Path) -> Path:
    return folder(root) / DB_NAME


def _plural(word: str) -> str:
    word = _US.get(word, word)
    if word.endswith("y") and word[-2:-1] not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith(("s", "sh", "ch", "x")):
        return word + "es"
    return word + "s"


def industries() -> list[dict[str, Any]]:
    """Each industry with what its party, item and transaction are called (singular and plural)."""
    out = []
    for key, cfg in datagen.INDUSTRIES.items():
        words = {k: _US.get(cfg[c], cfg[c]) for k, c in (("party", "party"), ("item", "item"), ("transaction", "txn"))}
        out.append({"id": key, "name": key.replace("_", " ").capitalize(), **words,
                    "plural": {k: _plural(v) for k, v in words.items()}})
    return out


def _industry(v: Any) -> str:
    if not isinstance(v, str) or v not in datagen.INDUSTRIES:
        raise ValueError(f"industry is one of {', '.join(datagen.INDUSTRIES)}")
    return v


def _scale(v: Any) -> str | int:
    if isinstance(v, str) and v in datagen.SCALES:
        return v
    if isinstance(v, bool) or not isinstance(v, int) or not 100 <= v <= datagen.MAX_CUSTOM:
        raise ValueError(f"scale is S, M, L or a whole number of transactions from 100 to {datagen.MAX_CUSTOM:,}")
    return v


def _seed(v: Any) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= MAX_SEED:
        raise ValueError(f"seed is a whole number from 0 to {MAX_SEED:,}")
    return v


def make(root: Path, industry: Any, scale: Any, seed: Any) -> dict[str, Any]:
    """Make (or make again) one industry's tables in the practice database and keep its manifest."""
    ind, sc, sd = _industry(industry), _scale(scale), _seed(seed)
    db = database(root)
    db.parent.mkdir(parents=True, exist_ok=True)
    try:
        con = duckdb.connect(str(db))
    except duckdb.Error as exc:            # held open by a notebook or another app
        raise ValueError("The practice database is open somewhere else. Close it there and try again.") from exc
    try:
        man = datagen.generate(con, ind, sc, sd)
    finally:
        con.close()
    jsonfile.write_json(folder(root) / f"{ind}.json", man)
    return check(man, ind)


def check(doc: Any, industry: str) -> dict[str, Any]:
    """A manifest, field by field; raises ValueError when it doesn't pass."""
    if not isinstance(doc, dict) or doc.get("industry") != industry:
        raise ValueError("not this industry's manifest")
    tables = doc.get("tables")
    if not isinstance(tables, dict) or set(tables) != set(datagen.TABLES) \
            or not all(isinstance(n, int) and not isinstance(n, bool) and 0 <= n <= 10**9 for n in tables.values()):
        raise ValueError("tables")
    problems = doc.get("problems")
    if not isinstance(problems, list) or len(problems) != len(datagen.PROBLEMS):
        raise ValueError("problems")
    clean = []
    for p, kind in zip(problems, datagen.PROBLEMS, strict=True):
        if not isinstance(p, dict) or p.get("kind") != kind or isinstance(p.get("rows"), bool) \
                or not isinstance(p.get("rows"), int) or not 0 <= p["rows"] <= 10**9 \
                or not isinstance(p.get("how_to_find"), str) or len(p["how_to_find"]) > 300 \
                or not isinstance(p.get("table"), str) or len(p["table"]) > 60:
            raise ValueError("problem")
        clean.append({"kind": kind, "table": p["table"], "rows": p["rows"], "how_to_find": p["how_to_find"]})
    return {"industry": industry, "scale": _scale(doc.get("scale")), "seed": _seed(doc.get("seed")),
            "tables": {t: tables[t] for t in datagen.TABLES}, "problems": clean}


def made(root: Path) -> list[dict[str, Any]]:
    """The manifests of the datasets made on this PC, in the generator's industry order."""
    out = []
    for ind in datagen.INDUSTRIES:
        p = folder(root) / f"{ind}.json"
        if not p.is_file():
            continue
        doc = jsonfile.read_store(p, None)
        try:
            out.append(check(doc, ind))
        except (ValueError, TypeError) as exc:
            _log.warning("A practice dataset's manifest was left out because it doesn't look right: %s", str(exc)[:200])
    return out
