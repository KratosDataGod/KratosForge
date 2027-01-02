"""Saved Forge assets: configured blocks, cells and notebook parts kept in a library folder.

An asset is one JSON file, ``<id>.json`` (schema ``kratosforge/forge-asset@1``), in a library folder:

- Personal library: ``forge-library`` in the app's data folder, on this PC only, works offline.
- Project library: ``forge-library`` in a Git repository opened in Source control; the person commits
  and pushes it, so the team gets it through Git (as SQL templates do, sql_templates_service.py).
- The standard library is the blocks in this package (read-only). An enterprise library is a later
  step (docs/forge-blocks/architecture.md); it will distribute files of this same format.

Rules:

- Saving never replaces a different asset: a new asset gets a new random id, and saving over an
  existing one needs the version it was read at (``base_version``), so two edits can't silently
  overwrite each other. Each save keeps the previous version's cells in ``history`` (last 20).
- A standard block update never changes a saved asset. ``status()`` says when the block has a newer
  version and whether the saved code was customized; the person chooses to regenerate.
- Imported assets are untrusted: they get a new id, ``origin: "imported"`` and ``trusted: false``,
  are checked against size limits, and nothing in them runs until a person inserts the cells and runs
  them like any other code. A block configuration in an import is only ever re-checked with
  ``forge_blocks.configure`` before code is generated from it.

- Trust is never taken from a file. A library folder can arrive through Git, so a file there can say
  anything, including ``"trusted": true``. ``load``, ``list_assets`` and ``clone`` report ``trusted``
  as true only when the caller says the folder is this PC's personal library (``personal=True``),
  the stored flag is true and the asset wasn't imported. Everything in a project library reads as
  untrusted. A UI must never relax a warning or a step based on the stored flag; it uses what these
  functions report.
- One damaged file never breaks a library: each file's shape is checked when it's read, and a file
  that fails is listed as damaged. Links (symlinks) are not followed.

- Marketplace fields (WR-918) are optional and describe an asset; they never grant anything. An asset may
  carry ``marketplace``: ``licence`` (a short licence id such as MIT or proprietary), ``price_class``
  (free, included or paid), ``entitlement`` (the commercial catalog capability it belongs to, as a dotted
  id) and ``publisher``. Each is shape-checked when read; an unknown key makes the file damaged. Whether
  anything is available is decided by the app's entitlement check, never by these fields.
- ``integrity`` is computed from the asset's cells when it is read or exported (``integrity()``), never
  taken from a file: a value stored in a file is replaced.

Only the folder a caller passes is read or written, and file names are the asset's id (32 hex
characters) only, so a name can't reach another folder.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Any

from .. import jsonfile
from . import configure, generate, get

SCHEMA = "kratosforge/forge-asset@1"
FOLDER = "forge-library"
KINDS = ("block", "cells", "notebook")
MAX_FILE = 2 * 1024 * 1024
MAX_LIST_BYTES = 64 * 1024 * 1024  # what one listing reads in all; later files aren't read
MAX_CELLS = 200
MAX_SOURCE = 200 * 1024
MAX_NAME = 100
MAX_TAGS = 20
MAX_TAG = 40
MAX_HISTORY = 20
MAX_ASSETS = 2000
_ID = re.compile(r"[0-9a-f]{32}")
PRICE_CLASSES = ("free", "included", "paid")
_LICENCE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+-]{0,39}")
_FEATURE_ID = re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){2}")


class Conflict(ValueError):
    """The asset changed since it was read (or was deleted); read it again before saving."""


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def _one_line(value: Any, limit: int, what: str, required: bool = False) -> str:
    text = "" if value is None else value
    if not isinstance(text, str):
        raise ValueError(f"The {what} must be text.")
    text = text.strip()
    if required and not text:
        raise ValueError(f"Give the asset a {what}.")
    if len(text) > limit or any(ord(c) < 32 for c in text):
        raise ValueError(f"Use a {what} of up to {limit} characters on one line.")
    return text


def _cells(cells: Any) -> list[dict[str, Any]]:
    if not isinstance(cells, list) or not cells:
        raise ValueError("An asset needs at least one cell.")
    if len(cells) > MAX_CELLS:
        raise ValueError(f"An asset can hold up to {MAX_CELLS} cells.")
    out = []
    for c in cells:
        if not isinstance(c, dict) or c.get("type") not in ("code", "markdown") or not isinstance(c.get("source"), str):
            raise ValueError("Each cell needs a type (code or markdown) and its text.")
        if len(c["source"]) > MAX_SOURCE:
            raise ValueError(f"A cell can hold up to {MAX_SOURCE // 1024} KB.")
        meta: dict[str, Any] = c["meta"] if isinstance(c.get("meta"), dict) else {}
        fb = meta.get("forge_block")
        keep_meta = {"forge_block": {k: str(fb[k])[:80] for k in ("id", "version", "engine") if k in fb}} \
            if isinstance(fb, dict) else {}
        out.append({"type": c["type"], "source": c["source"], "meta": keep_meta})
    return out


def _source(source: Any) -> dict[str, Any] | None:
    """The block configuration an asset was generated from: kept only if it names a real block and engine."""
    if source is None:
        return None
    if not isinstance(source, dict):
        raise ValueError("source must be an object.")
    block_id, engine, version, config = source.get("block"), source.get("engine"), source.get("version"), source.get("config")
    if not (isinstance(block_id, str) and isinstance(engine, str) and isinstance(version, str) and isinstance(config, dict)):
        raise ValueError("source needs block, version, engine and config.")
    try:
        get(block_id)
    except KeyError:
        return {"block": block_id[:80], "version": version[:20], "engine": engine[:20], "config": {}, "unknown_block": True}
    return {"block": block_id, "version": version[:20], "engine": engine[:20], "config": config}


def _marketplace(value: Any) -> dict[str, str] | None:
    """Optional marketplace fields (WR-918), shape-checked. Descriptive only: nothing here grants anything."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("marketplace must be an object.")
    unknown = sorted(set(value) - {"licence", "price_class", "entitlement", "publisher"})
    if unknown:
        raise ValueError(f"marketplace has unknown fields: {', '.join(map(str, unknown))[:80]}.")
    out: dict[str, str] = {}
    if "licence" in value:
        if not isinstance(value["licence"], str) or not _LICENCE_ID.fullmatch(value["licence"]):
            raise ValueError("marketplace licence must be a short licence id, such as MIT or proprietary.")
        out["licence"] = value["licence"]
    if "price_class" in value:
        if value["price_class"] not in PRICE_CLASSES:
            raise ValueError(f"marketplace price_class must be one of {', '.join(PRICE_CLASSES)}.")
        out["price_class"] = value["price_class"]
    if "entitlement" in value:
        if not isinstance(value["entitlement"], str) or not _FEATURE_ID.fullmatch(value["entitlement"]):
            raise ValueError("marketplace entitlement must be a catalog capability id, such as academy.labs.local_exercises.")
        out["entitlement"] = value["entitlement"]
    if "publisher" in value:
        out["publisher"] = _one_line(value["publisher"], MAX_NAME, "publisher", required=True)
    return out


def integrity(asset: dict[str, Any]) -> str:
    """A SHA-256 of the asset's cells as they are now: computed here, never read from a file."""
    body = json.dumps(asset.get("cells", []), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()


def new_asset(name: str, cells: list[dict[str, Any]], *, kind: str = "cells", description: str = "",
              tags: list[str] | None = None, source: dict[str, Any] | None = None, origin: str = "personal",
              academy: str = "", marketplace: dict[str, Any] | None = None) -> dict[str, Any]:
    """A new, checked asset (not yet saved)."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    tags = tags or []
    if not isinstance(tags, list) or len(tags) > MAX_TAGS:
        raise ValueError(f"Use up to {MAX_TAGS} tags.")
    now = _now()
    market = _marketplace(marketplace)
    return {
        **({"marketplace": market} if market is not None else {}),
        "schema": SCHEMA, "id": uuid.uuid4().hex, "version": 0, "kind": kind,
        "name": _one_line(name, MAX_NAME, "name", required=True),
        "description": _one_line(description, 500, "description"),
        "tags": sorted({_one_line(t, MAX_TAG, "tag", required=True).lower() for t in tags}),
        "favorite": False, "origin": _one_line(origin, 80, "origin", required=True), "trusted": True,
        "academy": _one_line(academy, 80, "lesson id"),
        "source": _source(source), "cells": _cells(cells), "created": now, "updated": now, "history": [],
    }


def from_generated(gen: dict[str, Any], name: str, **kw: Any) -> dict[str, Any]:
    """An asset from ``forge_blocks.generate``'s result, remembering the block and configuration."""
    src = {"block": gen["block"], "version": gen["version"], "engine": gen["engine"], "config": gen["config"]}
    kw.setdefault("tags", [get(gen["block"]).data["category"]])
    return new_asset(name, gen["cells"], kind="block", source=src, **kw)


def _path(folder: Path, asset_id: str) -> Path:
    if not isinstance(asset_id, str) or not _ID.fullmatch(asset_id):
        raise ValueError("That isn't an asset id.")
    return Path(folder) / f"{asset_id}.json"


def _read(path: Path, personal: bool = False) -> dict[str, Any]:
    """A saved asset, its shape checked as a save would check it; ValueError if the file is damaged.
    ``trusted`` is replaced by what this PC can vouch for (see the module notes)."""
    if path.is_symlink():
        raise ValueError(f"{path.name} is a link; libraries don't follow links.")
    if path.stat().st_size > MAX_FILE:
        raise ValueError(f"{path.name} is larger than {MAX_FILE // (1024 * 1024)} MB.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema") != SCHEMA:
            raise ValueError("not a Forge asset")
        if data.get("id") != path.stem or type(data.get("version")) is not int or data["version"] < 1:
            raise ValueError("id or version is wrong")
        if data.get("kind") not in KINDS:
            raise ValueError("unknown kind")
        f: dict[str, Any] = data
        new_asset(f.get("name", ""), f.get("cells", []), kind=f["kind"], description=f.get("description", ""),
                  tags=f.get("tags", []), source=f.get("source"), origin=f.get("origin", ""),
                  academy=f.get("academy", ""), marketplace=f.get("marketplace"))
        for k in ("created", "updated"):
            if not isinstance(data.get(k, ""), str):
                raise ValueError(f"{k} must be text")
        if not isinstance(data.get("history", []), list):
            raise ValueError("history must be a list")
    except (ValueError, TypeError, AttributeError, KeyError, RecursionError, UnicodeDecodeError) as exc:
        raise ValueError(f"{path.name} isn't a readable Forge asset ({str(exc)[:120]}).") from None
    data["trusted"] = bool(personal and data.get("trusted") is True and data.get("origin") != "imported")
    data["integrity"] = integrity(data)   # computed: a value stored in the file is never used
    return data


def load(folder: Path, asset_id: str, personal: bool = False) -> dict[str, Any]:
    """One asset. Pass personal=True only for this PC's personal library (see the module notes on trust)."""
    path = _path(folder, asset_id)
    if not path.exists() and not path.is_symlink():
        raise KeyError("There's no such asset in this library.")
    return _read(path, personal)


def save(folder: Path, asset: dict[str, Any], base_version: int | None = None) -> dict[str, Any]:
    """Write an asset; returns it as saved (version + 1). A new asset (no file yet) needs no base_version;
    an existing one needs the version it was read at, or Conflict is raised and nothing is written."""
    checked = new_asset(asset.get("name", ""), asset.get("cells", []), kind=asset.get("kind", "cells"),
                        description=asset.get("description", ""), tags=asset.get("tags", []),
                        source=asset.get("source"), origin=asset.get("origin", "personal"), academy=asset.get("academy", ""),
                        marketplace=asset.get("marketplace"))
    path = _path(folder, asset.get("id", ""))
    folder = Path(folder)
    if path.exists() or path.is_symlink():
        current = _read(path, personal=True)  # the stored flag, kept as it was; readers decide trust
        if base_version is None or base_version != current.get("version"):
            raise Conflict("This asset changed since it was opened. Open it again, then save.")
        history = ([{"version": current["version"], "updated": current.get("updated"), "cells": current.get("cells", [])}]
                   + list(current.get("history", [])))[:MAX_HISTORY]
        checked.update(id=current["id"], created=current.get("created", checked["created"]), history=history,
                       version=int(current["version"]) + 1, favorite=bool(asset.get("favorite", current.get("favorite"))),
                       trusted=current.get("trusted") is True and current.get("origin") != "imported",
                       origin=current.get("origin", checked["origin"]))
    else:
        if base_version is not None:
            raise Conflict("This asset was deleted since it was opened.")
        if folder.exists() and sum(1 for _ in folder.glob("*.json")) >= MAX_ASSETS:
            raise ValueError(f"A library holds up to {MAX_ASSETS} assets.")
        checked.update(id=asset["id"], version=1, favorite=bool(asset.get("favorite", False)),
                       trusted=bool(asset.get("trusted", True)))
    folder.mkdir(parents=True, exist_ok=True)
    jsonfile.write_text(path, json.dumps(checked, indent=2, ensure_ascii=False) + "\n", newline="\n")
    return checked


def list_assets(folder: Path, query: str = "", tag: str = "", favorites: bool = False,
                personal: bool = False) -> list[dict[str, Any]]:
    """Summaries of a library's assets (no cells), newest first, with each one's status(). Pass
    personal=True only for this PC's personal library (see the module notes on trust). One listing reads at
    most MAX_LIST_BYTES; files past that aren't read or listed."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    words = [w for w in query.lower().split() if w][:10]
    out = []
    budget = MAX_LIST_BYTES
    for path in sorted(folder.glob("*.json"))[:MAX_ASSETS]:
        if not _ID.fullmatch(path.stem):
            continue
        try:
            size = path.lstat().st_size
        except OSError:
            size = 0
        if size <= MAX_FILE:  # a bigger file is refused by _read unread, so it costs nothing
            if size > budget:
                if not (words or tag or favorites):  # listed, so the cut-off isn't silent
                    out.append({"id": path.stem, "name": path.name, "unread": True})
                continue
            budget -= size
        try:
            a = _read(path, personal)
        except (OSError, ValueError):
            if not (words or tag or favorites):  # shown so it can be found and fixed, but never as a match
                out.append({"id": path.stem, "name": path.name, "damaged": True})
            continue
        hay = " ".join([a.get("name", ""), a.get("description", ""), " ".join(a.get("tags", [])),
                        (a.get("source") or {}).get("block", "")]).lower()
        if words and not all(w in hay for w in words):
            continue
        if tag and tag.lower() not in a.get("tags", []):
            continue
        if favorites and not a.get("favorite"):
            continue
        item = {k: a.get(k) for k in ("id", "name", "description", "kind", "tags", "favorite", "origin", "trusted",
                                      "version", "updated", "academy")}
        item["block"] = (a.get("source") or {}).get("block")
        item.update(status(a))
        out.append(item)
    out.sort(key=lambda x: str(x.get("updated") or ""), reverse=True)
    return out


def status(asset: dict[str, Any]) -> dict[str, Any]:
    """{"customized", "upgrade_available", "latest_version"} for an asset made from a block; for others, all None.

    customized: the saved code differs from what the block writes today for the same configuration at
    the same version (the person edited it). upgrade_available: the standard block has a newer version."""
    src = asset.get("source") or {}
    if not src or src.get("unknown_block"):
        return {"customized": None, "upgrade_available": None, "latest_version": None}
    try:
        block = get(src["block"])
    except (KeyError, TypeError):
        return {"customized": None, "upgrade_available": None, "latest_version": None}
    latest = block.version
    customized: bool | None = None
    if src.get("version") == latest:
        try:
            regenerated = generate(src["block"], src.get("config", {}), src.get("engine", ""))["code"]
            saved = next((c["source"] for c in asset.get("cells", []) if c.get("type") == "code"), "")
            customized = saved != regenerated
        except (ValueError, KeyError, TypeError, AttributeError):
            customized = None
    return {"customized": customized, "upgrade_available": _newer(latest, src.get("version", "")), "latest_version": latest}


def _newer(a: str, b: str) -> bool:
    def parts(v: str) -> tuple[int, ...]:
        try:
            return tuple(int(x) for x in v.split("."))
        except ValueError:
            return (0,)
    return parts(a) > parts(b)


def set_favorite(folder: Path, asset_id: str, favorite: bool) -> dict[str, Any]:
    a = load(folder, asset_id)  # trusted reads false here; save keeps the stored flag, not this one
    a["favorite"] = bool(favorite)
    return save(folder, a, base_version=a["version"])


def clone(folder: Path, asset_id: str, name: str, to_folder: Path | None = None,
          personal: bool = False) -> dict[str, Any]:
    """A copy with a new id (in the same library, or another one, such as personal to project). The copy
    is trusted only if the original was read as trusted (personal=True for this PC's personal library)."""
    a = load(folder, asset_id, personal)
    copy = new_asset(name, a["cells"], kind=a.get("kind", "cells"), description=a.get("description", ""),
                     tags=a.get("tags", []), source=a.get("source"), origin=a.get("origin", "personal"),
                     academy=a.get("academy", ""))
    copy["trusted"] = bool(a.get("trusted", True))
    return save(to_folder or folder, copy)


def export_text(asset: dict[str, Any]) -> str:
    """The asset as a file to share: without its history."""
    out = {k: v for k, v in asset.items() if k != "history"}
    out["integrity"] = integrity(asset)   # for the reader to compare; an importer computes its own
    return json.dumps(out, indent=2, ensure_ascii=False) + "\n"


def import_text(text: str, origin: str = "imported") -> dict[str, Any]:
    """An asset from a shared file: checked, given a new id, marked untrusted. Not saved yet."""
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_FILE:
        raise ValueError(f"The file must be text of up to {MAX_FILE // (1024 * 1024)} MB.")
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"The file isn't JSON: {exc}") from None
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise ValueError("The file isn't a Forge asset (kratosforge/forge-asset@1).")
    a = new_asset(data.get("name", ""), data.get("cells", []), kind=data.get("kind", "cells") if data.get("kind") in KINDS else "cells",
                  description=data.get("description", ""), tags=data.get("tags", []) if isinstance(data.get("tags"), list) else [],
                  source=data.get("source"), origin=origin, marketplace=data.get("marketplace"))
    a["trusted"] = False
    a["integrity"] = integrity(a)   # computed from what was imported, never the file's own value
    if a["source"] and not a["source"].get("unknown_block"):
        _, errors = configure(a["source"]["block"], a["source"]["config"])
        if errors:
            a["source"]["config_problems"] = {k: v for k, v in errors.items()}
    return a
