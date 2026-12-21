"""learn/team.py (cov41): a guidance policy whose notes are empty adds nothing and says nothing."""

from __future__ import annotations

from fabric_desktop.learn import team

KNOWN = frozenset({"SQ002"})


def _names(pol):
    return team.GUIDANCE_RULE in str(pol.get("rule") or "")


def _noted(name, notes):
    return {"name": name, "rule": team.GUIDANCE_RULE, "owner": "Data platform", "version": 1, "hash": "b" * 64,
            "params": {"notes": {"value": notes}}}


def test_empty_notes_are_skipped_without_a_problem():
    got = team.team_notes([_noted("Empty", {}), _noted("Blank", ""), _noted("Real", {"SQ002": "Filter by date."})],
                          _names, KNOWN)
    assert [n["policy"] for n in got["notes"]["SQ002"]] == ["Real"] and got["problems"] == []
