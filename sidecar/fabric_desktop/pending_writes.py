"""A note on this PC's disk for each local-first OneLake write still waiting to commit (write_queue).

The queue holds its writes in memory, so a write still waiting when the app closes, crashes or the PC
loses power is gone. It is never written twice, but nobody would know. So each queued write leaves a
small note in ``<data folder>/pending_writes`` (which notebook, which table, overwrite or append, how
many rows, when it was queued; never the rows themselves), removed once the write commits or fails
in its cell. The next time the app starts, the notes left by processes that have ended are said
once (``leftovers``, which removes them) and never replayed: an append written again would double.

A note can outlive a write that did commit (the engine ended between the commit and the removal),
so the message says the write *may* not have been written and asks the person to check the table.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import time
import uuid
from pathlib import Path
from typing import Any

from . import jsonfile
from .redact import describe

_log = logging.getLogger(__name__)

FOLDER = "pending_writes"
MAX_SAID = 20  # notes named one by one at start; the rest are counted
STALE_TEMP_SECONDS = 3600  # a half-written note's temporary file (power cut mid-save) older than this goes


def note(root: Path, notebook: str, table: str, mode: str, rows: int | None) -> Path | None:
    """Leave the note for one queued write; None when it can't be saved (the write still goes ahead)."""
    from .schedule_service import process_identity
    path = root / FOLDER / f"{uuid.uuid4().hex}.json"
    record = {"notebook": notebook[:200], "table": table[:300], "mode": mode, "rows": rows,
              "queued_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "pid": os.getpid(),
              "identity": process_identity(os.getpid()), "pc": socket.gethostname()}
    try:
        jsonfile.write_json(path, record, indent=None)  # whole or not there: a power cut can't leave half
        return path
    except OSError as exc:
        _log.warning("Couldn't note the write to %s as waiting to reach OneLake: %s", table, describe(exc))
        return None


def done(path: Path | None) -> None:
    """The write committed or failed where the person sees it: its note goes."""
    if path is None:
        return
    try:
        jsonfile.unlink(path)
    except OSError as exc:  # it stays: the next start says the write may not have been written
        _log.warning("Couldn't remove the note %s for a finished OneLake write: %s", path.name, describe(exc))


def leftovers(root: Path) -> list[str]:
    """One plain line per write that was still waiting when its process ended, each said once: the
    notes are removed as they are read. A note whose process is still running (or may be) stays."""
    from .schedule_service import _pid_alive
    folder = root / FOLDER
    if not folder.is_dir():
        return []
    said: list[str] = []
    for path in sorted(folder.iterdir()):
        if path.name.startswith(".") and path.name.endswith(".tmp"):  # a save cut off before its swap
            _drop_stale_temp(path)
            continue
        if path.suffix != ".json":
            continue
        try:
            record = json.loads(jsonfile.read_text(path))
            if not isinstance(record, dict):
                raise ValueError("not a JSON object")
        except FileNotFoundError:
            continue  # its write just finished
        except (OSError, ValueError, RecursionError) as exc:
            _log.warning("A pending-write note (%s) couldn't be read: %s", path.name, describe(exc))
            record = {}
        if record and record.get("pc") == socket.gethostname() and _pid_alive(record.get("pid"), record.get("identity")):
            continue  # its process is still running: the write may still go in
        try:
            jsonfile.unlink(path)
        except OSError as exc:  # not said now, so it is said at a later start
            _log.warning("Couldn't remove the pending-write note %s: %s", path.name, describe(exc))
            continue
        said.append(message(record))
    if len(said) > MAX_SAID:
        rest = len(said) - MAX_SAID
        said = said[:MAX_SAID] + [(f"{rest} more table write{'s' if rest != 1 else ''} from notebooks may not have been "
                                   "written for the same reason. Check those tables too.")]
    return said


def message(record: dict[str, Any]) -> str:
    """What the person is told about one note; ``record`` is {} for a note that couldn't be read."""
    table = str(record.get("table") or "") or "a table"
    notebook = str(record.get("notebook") or "")
    what = {"append": "append", "overwrite": "overwrite"}.get(str(record.get("mode")), "write")
    rows = record.get("rows")
    detail = [what]
    if isinstance(rows, int) and not isinstance(rows, bool):
        detail.append(f"{rows:,} row{'s' if rows != 1 else ''}")
    when = _local_time(record.get("queued_at"))
    if when:
        detail.append(f"queued {when}")
    source = f'notebook "{notebook}"' if notebook else "a notebook"
    return (f"A write to {table} from {source} ({', '.join(detail)}) was still waiting to reach OneLake when "
            "KratosForge or its Python engine stopped. It may not have been written. Check the table's history "
            "before running the cell again. The write wasn't retried, so nothing was written twice.")


def _local_time(stamp: Any) -> str:
    try:
        when = time.strptime(str(stamp), "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return ""
    import calendar
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(calendar.timegm(when)))


def _drop_stale_temp(path: Path) -> None:
    try:
        if time.time() - path.stat().st_mtime > STALE_TEMP_SECONDS:
            path.unlink(missing_ok=True)
    except OSError as exc:  # in use or gone: tried again at the next start
        _log.info("Couldn't remove %s: %s", path.name, describe(exc))
