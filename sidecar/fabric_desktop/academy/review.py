"""Academy spaced review (ACP-04): what to look at again, and when, so a learner keeps what they learned.

A Leitner schedule with fixed intervals, so the same history on the same day always gives the same list:

    box 1  due 1 day after the answer        a wrong answer always goes back here
    box 2  3 days
    box 3  7 days
    box 4  16 days
    box 5  35 days                           a sure, right answer here stays here (kept)

A right answer moves up a box only when the learner was **sure**. Right but *unsure* or *guessed* keeps the
item in its box: a lucky guess is not knowing. Each answer records its confidence, so the learner (and
readiness) can tell recognising an answer apart from doing the work:

    question items   recognised: answered right and sure, at box 3 or above
    exercise items   did it: passed again from a blank start at box 3 or above

Repetition must not pass for knowledge. ``counts_for_knowledge()`` is False for an answer to an item already
seen ``EXPOSURE_LIMIT`` times in the last ``EXPOSURE_DAYS`` days, so drilling the same few questions can't lift
Knowledge in readiness.

``weak_objectives()`` names objectives the learner keeps getting wrong (``WEAK_WRONG`` or more wrong answers
on items for that objective in the last ``EXPOSURE_DAYS`` days), so remediation can point at a targeted exercise
instead of the whole module.

Pure functions over a plain dict (``new_state()``); nothing here reads or writes files, the network or the clock.
Dates are ISO ``YYYY-MM-DD`` strings passed in by the caller. No AI, no randomness.
"""

from __future__ import annotations

import copy
import datetime as dt
import re
from typing import Any

SCHEMA = "kratosforge/academy-review@1"
INTERVALS = (1, 3, 7, 16, 35)          # days until due, by box 1..5
TOP_BOX = len(INTERVALS)
CONFIDENCE = ("guessed", "unsure", "sure")
KINDS = ("question", "exercise")
SOLID_BOX = 3                          # from this box an item counts as recognised (question) or did it (exercise)
EXPOSURE_LIMIT = 3                     # answers to one item within EXPOSURE_DAYS before more stop counting
EXPOSURE_DAYS = 30
WEAK_WRONG = 2                         # wrong answers for an objective within EXPOSURE_DAYS that make it weak

_ITEM = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$")
_OBJECTIVE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}:[0-9][0-9.]*$")


def new_state() -> dict[str, Any]:
    """An empty review history."""
    return {"schema": SCHEMA, "items": {}}


def _day(stamp: str) -> dt.date:
    try:
        return dt.date.fromisoformat(str(stamp))
    except ValueError:
        raise ValueError(f"A day is YYYY-MM-DD, not {stamp!r}") from None


def _check(state: dict[str, Any]) -> None:
    if state.get("schema") != SCHEMA or not isinstance(state.get("items"), dict):
        raise ValueError(f"Not a review history ({SCHEMA})")


def record(state: dict[str, Any], item: str, *, kind: str, objective: str, correct: bool, confidence: str,
           today: str) -> dict[str, Any]:
    """The history with one more answer: a new copy, the input is left as it was.

    ``item`` is a question or exercise id (for example ``dp-700/1.1.1/q3`` or ``dp-700/E37``); ``objective`` is
    ``<pack>:<objective id>``. An answer for a day before the item's last one is refused, so a history can't be
    rewritten after the fact."""
    _check(state)
    if not _ITEM.fullmatch(str(item)):
        raise ValueError(f"Not an item id: {item!r}")
    if kind not in KINDS:
        raise ValueError(f"kind is one of {', '.join(KINDS)}")
    if not _OBJECTIVE.fullmatch(str(objective)):
        raise ValueError(f"objective is <pack>:<objective id>, like dp-700:2.2.9, not {objective!r}")
    if confidence not in CONFIDENCE:
        raise ValueError(f"confidence is one of {', '.join(CONFIDENCE)}")
    if not isinstance(correct, bool):
        raise ValueError("correct is true or false")
    day = _day(today)
    out = copy.deepcopy(state)
    it = out["items"].get(item)
    if it is None:
        it = {"kind": kind, "objective": objective, "box": 1, "answers": []}
        out["items"][item] = it
    elif it["kind"] != kind or it["objective"] != objective:
        raise ValueError(f"{item} was recorded as a {it['kind']} for {it['objective']}")
    if it["answers"] and _day(it["answers"][-1]["day"]) > day:
        raise ValueError(f"{item} already has an answer after {today}")
    if not correct:
        box = 1
    elif confidence == "sure":
        box = min(it["box"] + 1, TOP_BOX)
    else:
        box = it["box"]
    it["answers"].append({"day": day.isoformat(), "correct": correct, "confidence": confidence,
                          "counted": counts_for_knowledge(state, item, today)})
    it["box"] = box
    it["due"] = (day + dt.timedelta(days=INTERVALS[box - 1])).isoformat()
    return out


def counts_for_knowledge(state: dict[str, Any], item: str, today: str) -> bool:
    """Whether an answer to ``item`` today may count toward Knowledge: False once it has been answered
    ``EXPOSURE_LIMIT`` times in the ``EXPOSURE_DAYS`` days up to today."""
    _check(state)
    it = state["items"].get(item)
    if not it:
        return True
    since = _day(today) - dt.timedelta(days=EXPOSURE_DAYS)
    recent = [a for a in it["answers"] if _day(a["day"]) > since]
    return len(recent) < EXPOSURE_LIMIT


def due(state: dict[str, Any], today: str, limit: int | None = None) -> list[dict[str, Any]]:
    """Items due on or before ``today``: most overdue first, then the lowest box, then by id."""
    _check(state)
    day = _day(today)
    rows = [{"item": k, "kind": v["kind"], "objective": v["objective"], "box": v["box"], "due": v["due"],
             "overdue_days": (day - _day(v["due"])).days}
            for k, v in state["items"].items() if _day(v["due"]) <= day]
    rows.sort(key=lambda r: (-r["overdue_days"], r["box"], r["item"]))
    return rows if limit is None else rows[:max(0, int(limit))]


def weak_objectives(state: dict[str, Any], today: str) -> list[dict[str, Any]]:
    """Objectives answered wrong ``WEAK_WRONG`` or more times in the last ``EXPOSURE_DAYS`` days, with the
    items that went wrong; the most wrong first, then by objective."""
    _check(state)
    since = _day(today) - dt.timedelta(days=EXPOSURE_DAYS)
    wrong: dict[str, dict[str, Any]] = {}
    for k, v in state["items"].items():
        n = sum(1 for a in v["answers"] if not a["correct"] and _day(a["day"]) > since)
        if n:
            w = wrong.setdefault(v["objective"], {"objective": v["objective"], "wrong": 0, "items": []})
            w["wrong"] += n
            w["items"].append(k)
    out = [dict(w, items=sorted(w["items"])) for w in wrong.values() if w["wrong"] >= WEAK_WRONG]
    return sorted(out, key=lambda w: (-w["wrong"], w["objective"]))


def summary(state: dict[str, Any], today: str) -> dict[str, Any]:
    """Per objective: items tracked, due today, recognised (questions) and did it (exercises), kept apart.
    Plus the totals and the weak objectives."""
    _check(state)
    day = _day(today)
    by: dict[str, dict[str, int]] = {}
    for v in state["items"].values():
        s = by.setdefault(v["objective"], {"items": 0, "due": 0, "recognised": 0, "did_it": 0})
        s["items"] += 1
        s["due"] += _day(v["due"]) <= day
        last = v["answers"][-1] if v["answers"] else None
        solid = v["box"] >= SOLID_BOX and last is not None and last["correct"]
        if v["kind"] == "question":
            s["recognised"] += solid and last is not None and last["confidence"] == "sure"
        else:
            s["did_it"] += solid
    return {"objectives": dict(sorted(by.items())), "due": sum(s["due"] for s in by.values()),
            "items": sum(s["items"] for s in by.values()), "weak": weak_objectives(state, today)}


def from_exam(state: dict[str, Any], pack: str, rows: list[dict[str, Any]], today: str) -> dict[str, Any]:
    """The history with a finished exam's review rows added (``exam.review()``: ``q``, ``objective``,
    ``correct``; a row marked ``missing`` is skipped). The exam didn't ask for confidence, so a right answer counts
    as *unsure* (it stays in its box) and only practice with confidence moves an item up."""
    out = state
    for r in rows:
        if r.get("missing"):
            continue
        out = record(out, f"{pack}/{r['q']}", kind="question", objective=f"{pack}:{r['objective']}",
                     correct=r.get("correct") is True, confidence="unsure", today=today)
    return out
