"""Forge Blocks for the notebook's Blocks panel and the Library page (WR-852, WR-853; Preview).

The panel lists the standard blocks (forge_blocks), checks a configuration and shows the code a block
writes; Insert puts those cells in the notebook, where nothing runs until the person runs them. The
Library page lists saved assets (forge_blocks/library.py) in two kinds of place, and nowhere else:

- ``mine``: the ``forge-library`` folder in the app's data folder, on this PC only. Only this place
  is read with ``personal=True``, so only assets this PC saved there can read as trusted.
- A Git repository opened in Source control: its ``forge-library`` folder. Everything there reads as
  untrusted, whatever its files say, because anyone who can push to the repository can change them.

A call names a place and an asset id (32 hex characters), never a path. Nothing here runs code or
calls Fabric.

An Academy exercise can open as a notebook (WR-854, academy/notebook_starter.py): the notebook remembers
its exercise (``fabric_desktop.academy`` in its metadata), and Check my work grades the SQL its answer
cell holds with the exercise's own validation (academy_validate), so a pass is recorded as on the
Academy page.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import forge_blocks as fb
from .academy import exercises as academy_exercises
from .filenames import file_stem
from .notebook import check_notebook_name
from .academy import notebook_starter
from .forge_blocks import library

METHODS = {"forge_blocks_catalog", "forge_block_describe", "forge_block_generate",
           "forge_library_list", "forge_library_get", "forge_library_save_block", "forge_library_favorite",
           "forge_library_import", "forge_library_copy", "forge_library_save_cells",
           "forge_lesson_open", "forge_lesson_info", "forge_lesson_check"}

MINE = "mine"
MINE_LABEL = "My library"


class ForgeBlocksMixin:
    def _forge_places(self) -> list[dict[str, Any]]:
        return self._template_places(library.FOLDER, MINE_LABEL)  # type: ignore[attr-defined]  # sql_templates_service.py

    def _forge_place(self, place: str) -> tuple[Path, bool]:
        """(the place's folder, whether it is this PC's personal library)."""
        for p in self._forge_places():
            if p["id"] == place:
                return self._contained(p), place == MINE  # type: ignore[attr-defined]
        raise ValueError(f"Pick {MINE_LABEL} or a repository opened in Source control.")

    def forge_blocks_catalog(self) -> dict[str, Any]:
        """Every standard block with where it has been run, and the engines and runtimes they name."""
        return {"blocks": fb.catalog(), "categories": dict(fb.CATEGORIES), "engines": dict(fb.ENGINES),
                "runtimes": {k: v["label"] for k, v in fb.RUNTIMES.items()}}

    def forge_block_describe(self, block: str) -> dict[str, Any]:
        return fb.describe(block)

    def forge_block_generate(self, block: str, config: dict[str, Any], engine: str,
                             columns: list[str] | None = None) -> dict[str, Any]:
        """{"ok": true, ...generate's result} or {"ok": false, "errors": {setting: [problems]}}: the panel
        shows each problem beside its setting, so a configuration that doesn't check out isn't an error."""
        if columns is not None and (not isinstance(columns, list) or not all(isinstance(c, str) for c in columns)):
            columns = None
        _, errors = fb.configure(block, config, columns)
        if errors:
            return {"ok": False, "errors": errors}
        return {"ok": True, **fb.generate(block, config, engine, columns)}

    def forge_library_list(self, place: str = MINE, query: str = "", favorites: bool = False) -> dict[str, Any]:
        folder, personal = self._forge_place(place)
        places = [{"id": p["id"], "label": p["label"], "personal": p["id"] == MINE} for p in self._forge_places()]
        return {"place": place, "personal": personal, "places": places,
                "assets": library.list_assets(folder, str(query or "")[:200], favorites=bool(favorites), personal=personal)}

    def forge_library_get(self, place: str, asset_id: str) -> dict[str, Any]:
        folder, personal = self._forge_place(place)
        return library.load(folder, asset_id, personal=personal)

    def forge_library_save_block(self, place: str, block: str, config: dict[str, Any], engine: str, name: str,
                                 lesson: str = "") -> dict[str, Any]:
        """A configured block saved as a new asset: the code is generated here again from the checked
        configuration, so what is saved is what the block writes."""
        folder, _ = self._forge_place(place)
        gen = fb.generate(block, config, engine)
        return library.save(folder, library.from_generated(gen, name, origin="notebook", academy=lesson or ""))

    def forge_library_favorite(self, place: str, asset_id: str, favorite: bool) -> dict[str, Any]:
        folder, _ = self._forge_place(place)
        return library.set_favorite(folder, asset_id, bool(favorite))

    def forge_library_import(self, place: str, text: str) -> dict[str, Any]:
        """A picked asset file's text (sent by the page) saved as a new, untrusted asset."""
        folder, _ = self._forge_place(place)
        return library.save(folder, library.import_text(text))

    def forge_library_copy(self, place: str, asset_id: str, to_place: str, name: str = "") -> dict[str, Any]:
        """A copy with a new id in another place (personal to a project, say). It is trusted only if the
        original read as trusted."""
        folder, personal = self._forge_place(place)
        to_folder, _ = self._forge_place(to_place)
        original = library.load(folder, asset_id, personal=personal)
        return library.clone(folder, asset_id, (name or original.get("name") or "Copy")[:library.MAX_NAME],
                             to_folder=to_folder, personal=personal)

    def forge_library_save_cells(self, place: str, name: str, cells: list[dict[str, Any]], lesson: str = "",
                                 description: str = "") -> dict[str, Any]:
        """Notebook cells saved as a new asset (what a learner built in a lesson, say)."""
        folder, _ = self._forge_place(place)
        return library.save(folder, library.new_asset(name, cells, kind="cells", description=description,
                                                      origin="notebook", academy=lesson or ""))

    def forge_lesson_open(self, pack_id: str, exercise_id: str) -> dict[str, Any]:
        """A new notebook for an exercise (see academy/notebook_starter.py); returns it as open_notebook does."""
        pid, eid = str(pack_id), str(exercise_id)
        ex = academy_exercises.get(pid, eid)
        cells = notebook_starter.cells(pid, eid)
        store = self.notebooks  # type: ignore[attr-defined]
        base = check_notebook_name(file_stem(f"{ex['id']} {ex['title']}", "Exercise"))
        name, n = base, 2
        while store.path(name).exists():
            name, n = f"{base} ({n})", n + 1
        store.save(name, cells, None, "local")
        store.set_extra(name, "academy", {"pack": pid, "exercise": eid})
        return self.open_notebook(name)  # type: ignore[attr-defined]

    def forge_lesson_info(self, notebook: str) -> dict[str, Any] | None:
        """The exercise a notebook was opened for, with what Check my work proves and doesn't; None for others."""
        try:
            link = self.notebooks.extra(str(notebook), "academy")  # type: ignore[attr-defined]
        except (OSError, ValueError):
            return None
        if not isinstance(link, dict) or not isinstance(link.get("pack"), str) or not isinstance(link.get("exercise"), str):
            return None
        try:
            ex = academy_exercises.get(link["pack"], link["exercise"])
        except (KeyError, ValueError, OSError):
            return None
        return {"pack": link["pack"], "exercise": ex["id"], "title": ex["title"], "engine": ex.get("engine_label", ""),
                "verifies": list(ex.get("verifies") or []), "does_not_verify": list(ex.get("does_not_verify") or []),
                "suggested_block": "quality.required_fields" if "quarantine" in (ex["title"] + ex["objective_text"]).lower() else None}

    def forge_lesson_check(self, notebook: str, sources: list[str]) -> dict[str, Any]:
        """Check my work for a notebook opened from an exercise: the SQL in its answer cell, graded by the
        exercise's own validation on a fresh copy of its data."""
        info = self.forge_lesson_info(notebook)
        if not info:
            raise ValueError("This notebook wasn't opened from an Academy exercise.")
        if not isinstance(sources, list):
            raise ValueError("Send the notebook's cells.")
        answer = notebook_starter.answer_from([s for s in sources if isinstance(s, str)])
        self.academy_start(info["pack"], info["exercise"])  # type: ignore[attr-defined]
        return {**self.academy_validate(info["pack"], info["exercise"], answer), "lesson": info}  # type: ignore[attr-defined]
