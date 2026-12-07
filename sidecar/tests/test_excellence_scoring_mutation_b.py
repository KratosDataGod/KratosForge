"""Mutation batch 606: excellence/scoring.py re-scored (docs/quality/mutation/batch-606.md). A fully
assured score of exactly 100 shows as 100, not as the 99.9 kept for a gap that would round away."""

from __future__ import annotations

from fabric_desktop.excellence import profiles as pf, scoring
from fabric_desktop.excellence.controls import DIMENSIONS


def _profile(**weights: float) -> pf.Profile:
    w = {d: 0.0 for d in DIMENSIONS}
    w.update(weights)
    return pf.Profile(id="t", version="1", title="Test", weights=w)


def _outcome(cid: str, dimension: str, outcome: str = "pass") -> dict:
    return {"control_id": cid, "rule": cid, "dimension": dimension, "severity": "high", "outcome": outcome,
            "basis": "verified_configuration"}


def test_an_assured_score_of_exactly_100_shows_as_100():
    assert scoring._shown(100.0, 100.0, 1.0) == (100.0, 100.0, 100.0)
    out = scoring.score([_outcome("A", "security"), _outcome("B", "security")], _profile(security=1))
    assert out["overall"]["assured"] == 100.0
    assert out["dimensions"]["security"]["assured"] == 100.0


def test_an_assured_score_just_under_100_still_shows_the_gap():
    assert scoring._shown(99.99, 99.99, 1.0) == (99.9, 99.9, 100.0)
    assert scoring._shown(100.0, 100.5, 1.0)[1] == 100.0  # only a share under 100 is held at 99.9
