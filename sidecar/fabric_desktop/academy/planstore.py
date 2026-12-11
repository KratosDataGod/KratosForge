"""Academy study plan on this PC (ACP-07, board 9): the learner's settings and the weeks planner.py made,
kept in ``<root>/academy/plans/<pack>.json`` so the week view and Home show the same plan until the learner
plans again.

Only ids, dates and numbers are kept. On load every field is checked, an exercise that is no longer published is
dropped, and titles, modes and classes come from the pack that ships, never from the file, so an edited or
damaged file can't put words on screen or point anywhere else. A file that doesn't pass is treated as no plan
(logged), and a file that isn't JSON is set aside by jsonfile.read_json. Nothing here reaches the network.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from pathlib import Path
from typing import Any

from .. import jsonfile
from . import exercises, planner, registry

_log = logging.getLogger(__name__)

SCHEMA = "kratosforge/academy-plan@1"
MAX_DAYS = 730                       # a target date at most two years ahead
MAX_WEEKS = MAX_DAYS // 7 + 1
MAX_ITEMS = 500                      # per week; far more than any week's minutes can hold
_EX = re.compile(r"^[A-Z][A-Z0-9]{0,15}$")
_OBJ = re.compile(r"^[0-9][0-9.]{0,15}$")


def path(root: Path, pack_id: str) -> Path:
    """The plan file of a pack a learner can open; refuses planned or unknown packs."""
    registry.learner_pack(str(pack_id))
    return Path(root) / "academy" / "plans" / f"{pack_id}.json"


def _iso(v: Any) -> str:
    if not isinstance(v, str):
        raise ValueError("not a date")
    return dt.date.fromisoformat(v).isoformat()


def _int(v: Any, lo: int, hi: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError("not a whole number in range")
    return v


def _settings(s: Any) -> dict[str, Any]:
    if not isinstance(s, dict):
        raise ValueError("settings")
    hours = s.get("hours_per_week")
    if isinstance(hours, bool) or not isinstance(hours, (int, float)) or not 0 < hours <= planner.MAX_HOURS:
        raise ValueError("hours_per_week")
    target, template = s.get("target"), s.get("template")
    if (target is None) == (template is None):
        raise ValueError("target or template")
    if template is not None and template not in (*planner.TEMPLATES, planner.SELF_PACED):
        raise ValueError("template")
    return {"hours_per_week": hours, "target": None if target is None else _iso(target),
            "template": template, "made": _iso(s.get("made"))}


def make(readiness: dict[str, Any], pack_id: str, *, today: str, hours_per_week: Any,
         target: Any = None, template: Any = None) -> dict[str, Any]:
    """Plan from today with the pack's published exercises; the stored form (ids, dates, numbers)."""
    start = dt.date.fromisoformat(str(today))
    if target is not None:
        target = _iso(target)
        if (dt.date.fromisoformat(target) - start).days > MAX_DAYS:
            raise ValueError("Choose a target date within two years of today.")
    if template is not None:
        template = str(template)
    acts = [{k: e.get(k) for k in ("id", "title", "objectives", "mode", "minutes", "prerequisites")}
            for e in exercises.exercises(pack_id) if e.get("status") == "live"]
    p = planner.plan(readiness, acts, today=start.isoformat(), hours_per_week=hours_per_week, target=target,
                     template=template)
    weeks = [{"week": w["week"], "start": w["start"], "end": w["end"], "minutes": w["minutes"],
              "review_minutes": w["review_minutes"],
              "items": [{"kind": "practice_exam", "minutes": i["minutes"]} if i["kind"] == "practice_exam"
                        else {"kind": "exercise", "exercise": i["exercise"], "objective": i["objective"]}
                        for i in w["items"]]} for w in p["weeks"]]
    return {"schema": SCHEMA, "pack": pack_id,
            "settings": {"hours_per_week": hours_per_week, "target": target, "template": template, "made": start.isoformat()},
            "days": p["days"], "self_paced": p["self_paced"], "fits": p["fits"], "needed_minutes": p["needed_minutes"],
            "hours_per_week_to_fit": p["hours_per_week_to_fit"], "weeks": weeks,
            "unplanned": [{"exercise": u["exercise"], "objective": u["objective"], "reason": u["reason"]} for u in p["unplanned"]],
            "uncovered": list(p["uncovered"])}


def save(root: Path, plan: dict[str, Any]) -> None:
    jsonfile.write_json(path(root, plan["pack"]), plan)


def remove(root: Path, pack_id: str) -> bool:
    p = path(root, pack_id)
    if not p.exists():
        return False
    jsonfile.unlink(p)
    return True


def _list(v: Any, most: int) -> list[Any]:
    if v is None:
        return []
    if not isinstance(v, list) or len(v) > most:
        raise ValueError("not a list")
    return v


def _exercise(eid: Any, objective: Any, live: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(eid, str) or not _EX.fullmatch(eid) or eid not in live:
        return None                                  # no longer published: dropped
    e = live[eid]
    obj = objective if isinstance(objective, str) and _OBJ.fullmatch(objective) and objective in (e.get("objectives") or []) \
        else (e.get("objectives") or [None])[0]
    return {"kind": "exercise", "exercise": eid, "objective": obj, "title": e.get("title"), "mode": e.get("mode"),
            "class": e.get("class"), "minutes": int(e.get("minutes") or 0)}


def view(doc: Any, pack_id: str) -> dict[str, Any]:
    """A stored plan checked field by field, with titles from the pack; raises ValueError when it doesn't pass."""
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA or doc.get("pack") != pack_id:
        raise ValueError("not this pack's plan")
    live = {e["id"]: e for e in exercises.exercises(pack_id) if e.get("status") == "live"}
    raw_weeks = doc.get("weeks")
    if not isinstance(raw_weeks, list) or not 1 <= len(raw_weeks) <= MAX_WEEKS:
        raise ValueError("weeks")
    weeks = []
    for n, w in enumerate(raw_weeks, 1):
        if not isinstance(w, dict) or not isinstance(w.get("items"), list) or len(w["items"]) > MAX_ITEMS:
            raise ValueError("week")
        items = []
        for i in w["items"]:
            if isinstance(i, dict) and i.get("kind") == "practice_exam":
                items.append({"kind": "practice_exam", "minutes": _int(i.get("minutes"), 1, 10_000)})
            elif isinstance(i, dict) and i.get("kind") == "exercise":
                x = _exercise(i.get("exercise"), i.get("objective"), live)
                if x:
                    items.append(x)
            else:
                raise ValueError("item")
        weeks.append({"week": n, "start": _iso(w.get("start")), "end": _iso(w.get("end")),
                      "minutes": _int(w.get("minutes"), 0, planner.MAX_HOURS * 60),
                      "review_minutes": _int(w.get("review_minutes"), 0, planner.MAX_HOURS * 60), "items": items})
    unplanned = []
    for u in _list(doc.get("unplanned"), 1000):
        if not isinstance(u, dict):
            raise ValueError("unplanned")
        x = _exercise(u.get("exercise"), u.get("objective"), live)
        if x:
            unplanned.append({**x, "reason": "longer_than_a_week" if u.get("reason") == "longer_than_a_week" else "no_room"})
    to_fit = doc.get("hours_per_week_to_fit")
    if to_fit is not None and (isinstance(to_fit, bool) or not isinstance(to_fit, (int, float)) or not 0 < to_fit <= planner.MAX_HOURS):
        raise ValueError("hours_per_week_to_fit")
    return {"pack": pack_id, "settings": _settings(doc.get("settings")), "days": _int(doc.get("days"), 1, MAX_DAYS),
            "self_paced": doc.get("self_paced") is True, "fits": doc.get("fits") is True,
            "needed_minutes": _int(doc.get("needed_minutes"), 0, 10_000_000), "hours_per_week_to_fit": to_fit,
            "weeks": weeks, "unplanned": unplanned,
            "uncovered": [o for o in _list(doc.get("uncovered"), 500) if isinstance(o, str) and _OBJ.fullmatch(o)],
            "note": planner.NOTE}


def load(root: Path, pack_id: str) -> dict[str, Any] | None:
    """The learner's plan for a pack, checked; None when there's none or the file doesn't pass."""
    p = path(root, pack_id)
    doc = jsonfile.read_store(p, None)
    if doc is None:
        return None
    try:
        return view(doc, pack_id)
    except (ValueError, TypeError, AttributeError) as exc:
        _log.warning("The study plan for %s was left out because it doesn't look right: %s", pack_id, str(exc)[:200])
        return None
