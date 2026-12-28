"""Certification catalog (ACP board 11): every certification pack Academy ships, for the Path tab's
"Choose a certification" cards and a planned path's detail panel.

Reads only the bundled packs (registry.py, exercises.py, exam.py) and what the caller says the learner has
proved (``proved``: pack id -> objective ids, from readiness). A planned pack shows its objectives word for
word and the skills it shares with other packs; it is never opened, practised or examined (registry.learner_pack
still refuses it). Nothing here writes anything.
"""

from __future__ import annotations

import logging
from typing import Any

from . import exam, exercises, registry

_log = logging.getLogger(__name__)

# The card's chip. A pack with live exercises is opened from its card; a learner pack with none yet is a draft.
LIVE, DRAFT, PLANNED = "live", "draft", registry.PLANNED


def _shared_links(pid: str, cert: dict[str, Any], certs: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    """Objective id -> the same competency in other packs (``pack:objective``), both ways, sorted."""
    me = {o["id"]: set(o.get("shared") or []) for o in registry.objectives(cert)}
    for other, c in certs.items():
        if other == pid:
            continue
        for o in registry.objectives(c):
            for link in o.get("shared") or []:
                p, _, oid = str(link).partition(":")
                if p == pid and oid in me:
                    me[oid].add(f"{other}:{o['id']}")
    return {oid: sorted(links) for oid, links in me.items() if links}


def _all_certs() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for pid in registry.pack_ids():
        try:
            out[pid] = registry.certification(pid)
        except (OSError, ValueError) as exc:   # one damaged pack doesn't hide the others
            _log.warning("The certification catalog left out %s: %s", pid, exc)
    return out


def _counts(pid: str) -> tuple[int, int]:
    """(live exercises, questions) for a pack a learner can open."""
    try:
        live = sum(e.get("status") == "live" for e in exercises.exercises(pid))
    except (OSError, ValueError) as exc:          # a damaged exercises file: the card shows, with none
        _log.warning("The certification catalog couldn't count %s's exercises: %s", pid, exc)
        live = 0
    try:
        questions = len(exam.load_bank(pid)["questions"])
    except (OSError, ValueError) as exc:
        _log.warning("The certification catalog couldn't count %s's questions: %s", pid, exc)
        questions = 0
    return live, questions


def _card(pid: str, cert: dict[str, Any], certs: dict[str, dict[str, Any]], proved: set[str]) -> dict[str, Any]:
    pack = registry.pack(pid)
    planned = pack.get("status") == PLANNED
    live, questions = (0, 0) if planned else _counts(pid)
    state = PLANNED if planned else LIVE if live else DRAFT
    objs = registry.objectives(cert)
    links = _shared_links(pid, cert, certs)
    shared_with: dict[str, int] = {}
    for ls in links.values():
        for other in sorted({link.partition(":")[0] for link in ls}):
            shared_with[other] = shared_with.get(other, 0) + 1
    return {"id": pid, "code": pid.upper() if pack.get("vendor") == "Microsoft" else None,
            "title": cert.get("title") or pack.get("title") or pid, "vendor": pack.get("vendor"),
            "platform": cert.get("platform"), "state": state, "version": cert.get("version"),
            "verified_on": cert.get("verified_on"), "credential": cert.get("credential"),
            "renewal": cert.get("renewal"), "lifecycle": (cert.get("lifecycle") or {}).get("state"),
            "objectives": len(objs), "proved": sum(o["id"] in proved for o in objs),
            "exercises": live, "questions": questions, "shared_with": shared_with}


def certifications(proved: dict[str, set[str]] | None = None) -> list[dict[str, Any]]:
    """One card per pack: learner packs first (live before draft), then planned ones, each group by id."""
    proved = proved or {}
    certs = _all_certs()
    cards = [_card(pid, cert, certs, set(proved.get(pid) or ())) for pid, cert in certs.items()]
    order = {LIVE: 0, DRAFT: 1, PLANNED: 2}
    return sorted(cards, key=lambda c: (order[c["state"]], c["id"]))


def detail(pack_id: str, proved: dict[str, set[str]] | None = None) -> dict[str, Any]:
    """A pack's skills measured, word for word, with each objective's shared competencies (and whether the
    learner proved them in that pack) and Academy's hours estimate. Any pack, planned ones included."""
    pid = str(pack_id)
    registry.pack(pid)                                     # an unknown id raises before anything is read
    proved = proved or {}
    certs = _all_certs()
    if pid not in certs:
        raise ValueError(f"{pid}'s certification can't be read")
    cert = certs[pid]
    links = _shared_links(pid, cert, certs)
    titles = {p: (c.get("title") or p) for p, c in certs.items()}
    domains = []
    for d in cert.get("domains") or []:
        objs = [o for o in registry.objectives(cert) if o["domain"] == d.get("id")]
        domains.append({"id": d.get("id"), "title": d.get("title"), "weight": d.get("weight"),
                        "objectives": [{"id": o["id"], "text": o.get("text"), "skill": o["skill"],
                                        "shared": [{"pack": link.partition(":")[0], "objective": link.partition(":")[2],
                                                    "proved": link.partition(":")[2] in (proved.get(link.partition(":")[0]) or ())}
                                                   for link in links.get(o["id"], [])]} for o in objs]})
    source = cert.get("source") or {}
    return {**_card(pid, cert, certs, set(proved.get(pid) or ())), "domains": domains,
            "hours_estimate": cert.get("hours_estimate"), "source_url": source.get("url"),
            "pack_titles": titles}
