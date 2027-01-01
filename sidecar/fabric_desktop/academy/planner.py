"""Academy study planner (ACP-05): a week-by-week plan to a target date, from the learner's own evidence.

Deterministic: the same readiness, activities, dates and hours always give the same plan. No AI, no
randomness, nothing read or written here; the caller passes readiness (``readiness.readiness()``), the
activities it may schedule (published exercises: id, title, objectives, mode, minutes, prerequisites) and,
optionally, the weak objectives from spaced review (``review.weak_objectives()``, as it returns them, or just
their ``"objective"`` strings such as ``dp-700:2.1.2``).

How it plans:

1. **Length.** A target date, or a template: ``7``, ``14``, ``30``, ``60`` or ``90`` days, or ``self_paced``
   (planned ``SELF_PACED_WEEKS`` weeks ahead and planned again as the learner goes).
2. **Budget.** Hours a week, less ``REVIEW_SHARE`` kept for spaced review. A part week at the end gets its
   share of the hours.
3. **What's skipped.** Objectives already *shown* are left out (an objective that needs the platform is never
   shown on this PC, so it stays in). Exercises already passed are left out.
4. **Priority.** Domain weight (the middle of the published range) times how far the learner is from the
   objective: ``not_started`` 1.0, ``practised`` 0.6, plus ``WEAK_BOOST`` when knowledge answers or spaced
   review say it's weak. Ties keep the study guide's order.
5. **Order.** Guided before challenge before troubleshoot for each objective, prerequisites first, and the
   objectives taken in turns (interleaved), so a week mixes topics instead of finishing one before the next.
6. **Finish.** When the last week has room, a practice exam goes there.

When the work doesn't fit, the plan says so, lists what didn't fit, and gives the hours a week that would
(checked by planning again with them, so they really do); when even ``MAX_HOURS`` can't, it offers none.
An exercise longer than a whole week's study time is listed as too long for a week and the rest still plans.
The plan is KratosForge's suggestion, never a promise of passing.
"""

from __future__ import annotations

import datetime as dt
import math
from typing import Any

TEMPLATES = {"7": 7, "14": 14, "30": 30, "60": 60, "90": 90}
SELF_PACED = "self_paced"
SELF_PACED_WEEKS = 4
REVIEW_SHARE = 0.15            # of each week's minutes, kept for spaced review
WEAK_BOOST = 0.5            # enough that a weak, practised objective comes before a new one
STATE_FACTOR = {"not_started": 1.0, "practised": 0.6}
MODE_ORDER = {"guided": 0, "challenge": 1, "troubleshoot": 2}
PRACTICE_EXAM_MINUTES = 100
MAX_HOURS = 80
NOTE = ("A suggested plan from your evidence on this PC. It changes as you work, and it is not a prediction "
        "of passing the exam.")


def _day(stamp: str) -> dt.date:
    try:
        return dt.date.fromisoformat(str(stamp))
    except ValueError:
        raise ValueError(f"A day is YYYY-MM-DD, not {stamp!r}") from None


def _length(today: dt.date, target: str | None, template: str | None) -> tuple[int, bool]:
    """Days in the plan and whether it is self-paced."""
    if (target is None) == (template is None):
        raise ValueError("Give a target date or a template, not both")
    if template is not None:
        if template == SELF_PACED:
            return SELF_PACED_WEEKS * 7, True
        if str(template) not in TEMPLATES:
            raise ValueError(f"template is one of {', '.join([*TEMPLATES, SELF_PACED])}")
        return TEMPLATES[str(template)], False
    days = (_day(str(target)) - today).days
    if days < 1:
        raise ValueError("The target date must be after today")
    return days, False


def _order(acts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Activities with each one's prerequisites (those in the list) placed before it; otherwise as given."""
    by_id = {a["id"]: a for a in acts}
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def visit(a: dict[str, Any], path: tuple[str, ...]) -> None:
        if a["id"] in seen or a["id"] in path:
            return
        for p in a.get("prerequisites") or []:
            if p in by_id:
                visit(by_id[p], (*path, a["id"]))
        seen.add(a["id"])
        out.append(a)

    for a in acts:
        visit(a, ())
    return out


def plan(readiness: dict[str, Any], activities: list[dict[str, Any]], *, today: str, hours_per_week: float,
         target: str | None = None, template: str | None = None,
         weak: list[str] | None = None, _suggest: bool = True) -> dict[str, Any]:
    """The plan: weeks with their items, what was skipped as already shown, what didn't fit, and whether it fits."""
    start = _day(today)
    if isinstance(hours_per_week, bool) or not isinstance(hours_per_week, (int, float)) \
            or not 0 < hours_per_week <= MAX_HOURS:
        raise ValueError(f"hours_per_week is more than 0 and at most {MAX_HOURS}")
    days, self_paced = _length(start, target, template)
    weekly = hours_per_week * 60
    study = math.floor(weekly * (1 - REVIEW_SHARE))
    weights = {d["id"]: (d["weight"]["min"] + d["weight"]["max"]) / 2 for d in readiness["domains"]}
    weak_set = {w["objective"] if isinstance(w, dict) else str(w) for w in weak or []}
    pack = readiness["certification"]

    done = {e.split("/", 1)[-1] for o in readiness["objectives"] for m, v in o["measures"].items()
            if m != "knowledge" for e in v}
    shown = [o["id"] for o in readiness["objectives"] if o["state"] == "shown"]
    rank: list[tuple[float, int, dict[str, Any]]] = []
    for n, o in enumerate(readiness["objectives"]):
        if o["state"] == "shown":
            continue
        k = o["measures"]["knowledge"]
        weak_here = f"{pack}:{o['id']}" in weak_set or (k["answered"] >= 2 and k["correct"] < 0.7 * k["answered"])
        score = weights.get(o["domain"], 0) * (STATE_FACTOR.get(o["state"], 1.0) + (WEAK_BOOST if weak_here else 0))
        rank.append((-score, n, o))
    rank.sort(key=lambda r: (r[0], r[1]))

    queues: list[list[dict[str, Any]]] = []
    taken: set[str] = set()
    for _, _, o in rank:
        mine = [a for a in activities if o["id"] in (a.get("objectives") or []) and a["id"] not in done]
        mine.sort(key=lambda a: (MODE_ORDER.get(a.get("mode", ""), 9), a["id"]))
        q = [a for a in _order(mine) if a["id"] not in taken]
        taken |= {a["id"] for a in q}
        if q:
            queues.append([{**a, "_objective": o["id"]} for a in q])
    order: list[dict[str, Any]] = []
    while any(queues):                       # interleave: one from each objective in priority order, in turns
        for q in queues:
            if q:
                order.append(q.pop(0))

    n_weeks = math.ceil(days / 7)
    weeks: list[dict[str, Any]] = []
    for w in range(n_weeks):
        first = start + dt.timedelta(days=7 * w)
        last = min(first + dt.timedelta(days=6), start + dt.timedelta(days=days - 1))
        share = ((last - first).days + 1) / 7
        weeks.append({"week": w + 1, "start": first.isoformat(), "end": last.isoformat(),
                      "minutes": math.floor(study * share), "review_minutes": math.floor((weekly - study) * share),
                      "items": [], "used": 0})
    if not self_paced and weeks[-1]["minutes"] >= PRACTICE_EXAM_MINUTES:
        weeks[-1]["items"].append({"kind": "practice_exam", "minutes": PRACTICE_EXAM_MINUTES})
        weeks[-1]["used"] += PRACTICE_EXAM_MINUTES
    unplanned: list[dict[str, Any]] = []
    biggest = max(wk["minutes"] for wk in weeks)
    w = 0
    for a in order:
        mins = int(a.get("minutes") or 0)
        if mins > biggest:                   # no week can hold it: list it, and keep planning the rest
            unplanned.append({"exercise": a["id"], "objective": a["_objective"], "minutes": mins,
                              "reason": "longer_than_a_week"})
            continue
        while w < len(weeks) and weeks[w]["used"] + mins > weeks[w]["minutes"]:
            w += 1
        if w >= len(weeks):
            unplanned.append({"exercise": a["id"], "objective": a["_objective"], "minutes": mins,
                              "reason": "no_room"})
            continue
        weeks[w]["items"].append({"kind": "exercise", "exercise": a["id"], "title": a.get("title"),
                                  "objective": a["_objective"], "mode": a.get("mode"), "minutes": mins})
        weeks[w]["used"] += mins
    needed = sum(int(a.get("minutes") or 0) for a in order) + (0 if self_paced else PRACTICE_EXAM_MINUTES)
    fits = not unplanned
    suggest = None
    if not fits and not self_paced:
        longest = max(u["minutes"] for u in unplanned)
        suggest = max(math.ceil(needed / (1 - REVIEW_SHARE) / (days / 7) / 60 * 2) / 2,   # to the half hour
                      math.ceil(longest / (1 - REVIEW_SHARE) / 60 * 2) / 2)               # and the longest fits a week
        suggest = min(suggest, MAX_HOURS)
        # Weeks fill in order, so a week can end with room too small for the next activity: check the hours
        # really fit, and add half hours until they do (up to MAX_HOURS, where a very short plan may still not fit).
        def fits_at(h: float) -> bool:
            return plan(readiness, activities, today=today, hours_per_week=h, target=target, template=template,
                        weak=weak, _suggest=False)["fits"]

        if _suggest:
            while suggest < MAX_HOURS and not fits_at(suggest):
                suggest = min(suggest + 0.5, MAX_HOURS)
            if not fits_at(suggest):       # even MAX_HOURS can't fit it: no number is offered
                suggest = None
    return {"certification": pack, "start": start.isoformat(), "days": days, "self_paced": self_paced,
            "hours_per_week": hours_per_week, "weeks": weeks, "skipped_shown": shown, "unplanned": unplanned,
            "fits": fits, "needed_minutes": needed, "hours_per_week_to_fit": suggest,
            "uncovered": [o["id"] for _, _, o in rank if not any(o["id"] in (a.get("objectives") or []) for a in activities)],
            "note": NOTE}
