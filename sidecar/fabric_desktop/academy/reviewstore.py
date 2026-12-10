"""Academy spaced review on this PC (ACP-07 WR-758, board 10): the learner's review history (academy/review.py)
kept in ``<root>/academy/review.json``, filled from finished exams, and the questions due today.

Questions come into review from the learner's finished exams, diagnostics and drills (exam.ExamStore.finished),
once each, as review.from_exam records them. Single and multiple answer questions are reviewed here; the other
types (ordering, matching, code, hot area, yes or no) stay in Assessments for now. Exercises aren't added yet.

The file is the learner's own, but it is read as untrusted: on load every item is checked (id, kind, objective,
box, due date, each answer) and an item that doesn't pass is dropped and logged; a file that isn't a review
history reads as empty, and one that isn't JSON is set aside by jsonfile.read_json. Question words, options and
answers always come from the shipped bank, never from the file. Nothing here reaches the network.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from pathlib import Path
from typing import Any

from .. import jsonfile
from . import exam, review

_log = logging.getLogger(__name__)

REVIEWED_TYPES = ("single", "multiple")
MAX_ITEMS = 20_000
MAX_ANSWERS = 400                  # per item: more than a year of daily answers
MAX_IMPORTED = 10_000
DUE_SHOWN = 50                     # questions handed to the screen at a time
_SESSION = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def exam_store(root: Path) -> exam.ExamStore:
    """The learner's saved exams (the same folder academy_exam_service uses)."""
    return exam.ExamStore(Path(root) / "academy" / "exams")


def path(root: Path) -> Path:
    return Path(root) / "academy" / "review.json"


def _iso(v: Any) -> str:
    if not isinstance(v, str):
        raise ValueError("not a date")
    return dt.date.fromisoformat(v).isoformat()


def _answer(a: Any) -> dict[str, Any]:
    if not isinstance(a, dict) or not isinstance(a.get("correct"), bool) or a.get("confidence") not in review.CONFIDENCE \
            or not isinstance(a.get("counted"), bool):
        raise ValueError("answer")
    return {"day": _iso(a.get("day")), "correct": a["correct"], "confidence": a["confidence"], "counted": a["counted"]}


def _item(key: Any, v: Any) -> dict[str, Any]:
    if not isinstance(key, str) or not review._ITEM.fullmatch(key) or not isinstance(v, dict):
        raise ValueError("item id")
    if v.get("kind") not in review.KINDS or not isinstance(v.get("objective"), str) \
            or not review._OBJECTIVE.fullmatch(v["objective"]):
        raise ValueError("kind or objective")
    box = v.get("box")
    if isinstance(box, bool) or not isinstance(box, int) or not 1 <= box <= review.TOP_BOX:
        raise ValueError("box")
    answers = v.get("answers")
    if not isinstance(answers, list) or len(answers) > MAX_ANSWERS:
        raise ValueError("answers")
    clean = [_answer(a) for a in answers]
    if any(clean[n]["day"] > clean[n + 1]["day"] for n in range(len(clean) - 1)):
        raise ValueError("answers out of order")
    return {"kind": v["kind"], "objective": v["objective"], "box": box, "due": _iso(v.get("due")), "answers": clean}


def check(doc: Any) -> dict[str, Any]:
    """A stored history, field by field: items that don't pass are dropped (logged); anything else raises."""
    if not isinstance(doc, dict) or doc.get("schema") != review.SCHEMA or not isinstance(doc.get("items"), dict):
        raise ValueError("not a review history")
    if len(doc["items"]) > MAX_ITEMS:
        raise ValueError("too many items")
    items: dict[str, Any] = {}
    dropped = 0
    for k, v in doc["items"].items():
        try:
            items[k] = _item(k, v)
        except (ValueError, TypeError):
            dropped += 1
    if dropped:
        _log.warning("Spaced review left out %d item(s) that don't look right", dropped)
    imported = doc.get("imported") or []
    if not isinstance(imported, list) or len(imported) > MAX_IMPORTED:
        raise ValueError("imported")
    return {"schema": review.SCHEMA, "items": items,
            "imported": sorted({s for s in imported if isinstance(s, str) and _SESSION.fullmatch(s)})}


def load(root: Path) -> dict[str, Any]:
    doc = jsonfile.read_store(path(root), None)
    if doc is None:
        return {**review.new_state(), "imported": []}
    try:
        return check(doc)
    except (ValueError, TypeError) as exc:
        _log.warning("Spaced review started empty because its file doesn't look right: %s", str(exc)[:200])
        return {**review.new_state(), "imported": []}


def load_for_save(root: Path) -> dict[str, Any]:
    """``load`` before a save: a file that is out of reach raises instead of reading as empty, so a save can't
    replace a history it never read."""
    doc = jsonfile.read_store(path(root), None, for_save=True)
    if doc is None:
        return {**review.new_state(), "imported": []}
    try:
        return check(doc)
    except (ValueError, TypeError) as exc:
        _log.warning("Spaced review started empty because its file doesn't look right: %s", str(exc)[:200])
        return {**review.new_state(), "imported": []}


def save(root: Path, state: dict[str, Any]) -> None:
    jsonfile.write_json(path(root), check(state), indent=None)


def sync(state: dict[str, Any], pack: str, sessions: list[dict[str, Any]], bank: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """The history with every finished exam not seen before added, oldest first, on the day it finished.
    Only reviewed types come in; a row that can't be recorded (its item has a later answer already) is skipped."""
    seen = set(state.get("imported") or [])
    out, changed = state, False
    for s in sorted(sessions, key=lambda s: str(s.get("finished_at"))):
        sid = s.get("id")
        if not isinstance(sid, str) or sid in seen or s.get("pack") != pack:
            continue
        try:
            rows = exam.review(s, bank)
            day = _iso(str(s.get("finished_at") or "")[:10])
        except (exam.ExamError, ValueError, KeyError, TypeError) as exc:
            _log.info("Spaced review skipped exam %s: %s", sid, exc)
            rows, day = [], None
        for r in rows:
            if r.get("missing") or r.get("type") not in REVIEWED_TYPES or day is None:
                continue
            try:
                out = review.from_exam(out, pack, [r], day)
            except ValueError as exc:
                _log.info("Spaced review skipped %s/%s: %s", pack, r.get("q"), exc)
        out = {**out, "imported": sorted({*(out.get("imported") or []), sid})}
        seen.add(sid)
        changed = True
    return out, changed


def _question(pack: str, item: str, bank: dict[str, Any]) -> dict[str, Any] | None:
    prefix = f"{pack}/"
    if not item.startswith(prefix):
        return None
    q = bank["questions"].get(item[len(prefix):])
    return q if q is not None and q.get("type") in REVIEWED_TYPES else None


def due_questions(state: dict[str, Any], pack: str, bank: dict[str, Any], today: str) -> list[dict[str, Any]]:
    """The pack's questions due today that can be reviewed here, most overdue first, as the screen shows them:
    never which option is right."""
    out = []
    for d in review.due(state, today):
        q = _question(pack, d["item"], bank)
        if q is None:
            continue
        answers = state["items"][d["item"]]["answers"]
        out.append({"item": d["item"], "objective": d["objective"].split(":", 1)[1], "box": d["box"], "type": q["type"],
                    "stem": q["stem"], "options": [{"id": o["id"], "text": o["text"]} for o in q["options"]],
                    "picks": len(q["answer"]) if q["type"] == "multiple" else 1,
                    "seen": len(answers), "last": answers[-1]["day"] if answers else None})
    return out


def answer(state: dict[str, Any], pack: str, item: str, choice: Any, confidence: str, bank: dict[str, Any],
           today: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Check an answer against the shipped bank and record it. ``(state, result)``; the result has the right
    answer, the explanation and its source, and the item's new gap."""
    if not isinstance(item, str) or item not in state["items"]:
        raise ValueError("That question isn't in your review")
    q = _question(pack, item, bank)
    if q is None:
        raise ValueError("That question can't be reviewed here")
    if not isinstance(choice, list) or not 1 <= len(choice) <= len(q["options"]) \
            or not all(isinstance(c, str) for c in choice) or not set(choice) <= {o["id"] for o in q["options"]}:
        raise ValueError("Choose from the question's options")
    before = state["items"][item]["box"]
    correct = exam._correct(q, list(choice))
    out = review.record(state, item, kind="question", objective=state["items"][item]["objective"], correct=correct,
                        confidence=str(confidence), today=today)
    after = out["items"][item]
    sure_box = min(before + 1, review.TOP_BOX)
    return out, {"item": item, "correct": correct, "confidence": confidence, "key": list(q["answer"]),
                 "explanation": q.get("explanation"), "source": q.get("source"), "box": after["box"],
                 "due": after["due"], "gap_days": review.INTERVALS[after["box"] - 1],
                 "sure_gap_days": review.INTERVALS[sure_box - 1] if correct and confidence != "sure" and sure_box != before else None}


def boxes(state: dict[str, Any], pack: str) -> list[dict[str, Any]]:
    """How many of the pack's items sit in each box, with each box's gap in days."""
    prefix = f"{pack}:"
    n = [0] * review.TOP_BOX
    for v in state["items"].values():
        if v["objective"].startswith(prefix):
            n[v["box"] - 1] += 1
    return [{"box": b + 1, "days": review.INTERVALS[b], "items": n[b]} for b in range(review.TOP_BOX)]
