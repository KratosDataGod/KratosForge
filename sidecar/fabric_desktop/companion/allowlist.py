"""The items the person marked "Allow from phone" on this PC (MC-005; MC-ADR-005).

A phone can start only what is on this list, and only while it is unchanged since it was marked.
Marking is done on the PC (the Mobile companion page); nothing a phone sends can add to the list.

In the PoC an item is one of this PC's schedules (a notebook, a pipeline folder; metadata
environments come later), started the way the schedule's own "Run now" starts it. Each entry keeps
a hash of what the schedule runs, taken when it was marked:

- the schedule's target (what it runs and with which settings; when it runs doesn't count);
- a notebook: its cells (as the app's own change check, disk_stamp, sees them) and its lakehouse,
  workspace and compute;
- a pipeline: every file in its folder.

If any of that changed, the phone sees "Changed since you allowed it" and can't start it until it
is marked again. The phone never passes a parameter value; there are no presets in the PoC.

Kept in ``<data>/companion/allowed.json``.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

from ..jsonfile import read_json, write_json
from ..local_schedules import target_label

MAX_FILES = 500
MAX_BYTES = 50 * 1024 * 1024


class NotAllowed(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _folder_hash(folder: Path) -> str:
    if not folder.is_dir():
        raise NotAllowed("missing", "The pipeline folder isn't there any more.")
    files = sorted(p for p in folder.rglob("*") if p.is_file())
    if len(files) > MAX_FILES:
        raise NotAllowed("too_large", f"The pipeline folder has more than {MAX_FILES} files.")
    h, total = hashlib.sha256(), 0
    for p in files:
        data = p.read_bytes()
        total += len(data)
        if total > MAX_BYTES:
            raise NotAllowed("too_large", "The pipeline folder is too large to check.")
        h.update(p.relative_to(folder).as_posix().encode() + b"\0" + hashlib.sha256(data).digest())
    return h.hexdigest()


def fingerprint(svc: Any, schedule: dict[str, Any]) -> str:
    """What the schedule runs, as one hash. Raises NotAllowed for what the PoC can't pin down."""
    from ..notebook import disk_stamp

    target = schedule["target"]
    kind = target.get("kind")
    if kind == "notebook":
        nb = svc.notebooks.load(target.get("name", ""))
        raw = json.loads(svc.notebooks.path(target.get("name", "")).read_text(encoding="utf-8"))
        what: dict[str, Any] = {"cells": disk_stamp(raw), "lakehouse": nb.get("lakehouse"),
                                "workspace": nb.get("workspace"), "compute": nb.get("compute")}
    elif kind == "pipeline":
        what = {"folder": _folder_hash(Path(str(target.get("path", ""))))}
    else:
        raise NotAllowed("not_supported", "Only notebook and pipeline schedules can be allowed from the phone for now.")
    return _digest({"target": target, "what": what})


class AllowList:
    def __init__(self, svc: Any):
        self.svc = svc

    @property
    def file(self) -> Path:
        return Path(self.svc.root) / "companion" / "allowed.json"

    def _load(self) -> dict[str, Any]:
        data = read_json(self.file, {"items": {}})
        return data if isinstance(data, dict) and isinstance(data.get("items"), dict) else {"items": {}}

    def allow(self, schedule_id: str) -> dict[str, Any]:
        """Mark a schedule "Allow from phone" (the PC page calls this; never the phone)."""
        schedule = self.svc.pc_schedules.get(schedule_id)
        entry = {"id": schedule_id, "kind": "schedule", "name": target_label(schedule["target"]),
                 "hash": fingerprint(self.svc, schedule),
                 "allowed": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
        data = self._load()
        data["items"][schedule_id] = entry
        self.file.parent.mkdir(parents=True, exist_ok=True)
        write_json(self.file, data)
        return entry

    def disallow(self, schedule_id: str) -> None:
        data = self._load()
        if data["items"].pop(schedule_id, None) is not None:
            write_json(self.file, data)

    def _state(self, entry: dict[str, Any]) -> str:
        try:
            schedule = self.svc.pc_schedules.get(entry["id"])
        except LookupError:
            return "missing"
        try:
            return "ready" if fingerprint(self.svc, schedule) == entry.get("hash") else "changed"
        except NotAllowed as exc:
            return "missing" if exc.code == "missing" else "changed"
        except (OSError, ValueError, LookupError):
            return "changed"

    def runnable(self) -> list[dict[str, Any]]:
        """Every allowed item and whether it can start now: ready, changed (allow it again) or missing."""
        return [{"id": e["id"], "name": e.get("name", ""), "state": self._state(e)}
                for e in sorted(self._load()["items"].values(), key=lambda e: str(e.get("name", "")).lower())]

    def check(self, item_id: str) -> dict[str, Any]:
        """The entry, if it can start now. Raises NotAllowed otherwise."""
        entry = self._load()["items"].get(item_id) if isinstance(item_id, str) else None
        if entry is None:
            raise NotAllowed("not_allowed", "That item isn't allowed from the phone. Allow it on the PC first.")
        state = self._state(entry)
        if state == "missing":
            raise NotAllowed("missing", "That item isn't on this PC any more.")
        if state == "changed":
            raise NotAllowed("changed", "Changed since you allowed it. Allow it again on the PC.")
        return entry
