"""Settings > Editions engine calls (WR-905) and the always-available View as switcher."""

from __future__ import annotations

import pytest

from fabric_desktop import audit, server
from fabric_desktop.commercial import catalog as cat
from fabric_desktop.commercial import entitlements as ent
from fabric_desktop.commercial_service import METHODS, CommercialMixin


class Svc(CommercialMixin):
    pass


def test_methods_are_served_and_read_only():
    assert METHODS <= server.METHODS
    assert METHODS <= audit.READ_ONLY


def test_status_offers_every_edition_and_plan():
    status = Svc().commercial_status()
    assert status["mode"] == "community_preview"
    assert status["licence"] == {"state": "none", "edition": "community"}
    ids = [t["id"] for t in status["view_targets"]]
    catalog = cat.load()
    assert ids == catalog.edition_ids() + [p["id"] for p in catalog.plans]
    assert {f["id"] for f in status["families"]} >= {"academy", "professional", "enterprise"}


@pytest.mark.parametrize("target", [t["id"] for t in ent.view_targets(cat.load())])
def test_view_as_never_grants_anything(target):
    view = Svc().commercial_view_as(target)
    assert view["grants_access"] is False and "changes nothing" in view["note"]
    assert len(view["features"]) == len(cat.load().features)
    # Platform capabilities are in every view; training is in every view (Chris, 2026-12-11).
    included = {f["id"] for f in view["features"] if f["included"]}
    assert "platform.data.own_work" in included and "academy.dp700.training" in included


def test_view_as_does_not_change_real_decisions():
    before = ent.Entitlements(cat.load(), None, mode="community_preview").check("enterprise.capacity.optimization")
    Svc().commercial_view_as("enterprise")
    after = ent.Entitlements(cat.load(), None, mode="community_preview").check("enterprise.capacity.optimization")
    assert before == after and not after.entitled


def test_view_as_works_in_commercial_mode():
    data = cat.load()
    view = ent.view_as(data, "enterprise")
    assert view["counts"]["not_included"] == 0
    community = ent.view_as(data, "community")
    assert community["counts"]["not_included"] > 0


def test_plan_view_shows_its_edition_and_attributes():
    view = Svc().commercial_view_as("founding_professional")
    assert view["edition"]["id"] == "professional" and view["attributes"] == ["founding_forger"]
    assert view["plan"]["kind"] == "founding"
    assert view["counts"] == ent.view_as(cat.load(), "professional")["counts"]


@pytest.mark.parametrize("bad", ["gold", "", None, 7, "x" * 65])
def test_view_as_refuses_unknown_or_malformed(bad):
    with pytest.raises((KeyError, ValueError)):
        Svc().commercial_view_as(bad)


def test_compare():
    out = Svc().commercial_compare("community", "team")
    added = {f["id"] for items in out["adds"].values() for f in items}
    assert "enterprise.savings.central_tracking" in added
    with pytest.raises(ValueError):
        Svc().commercial_compare("community", None)


def test_matrix_is_development_only(monkeypatch):
    monkeypatch.delenv(ent.DEV_ENV, raising=False)
    with pytest.raises(PermissionError):
        Svc().commercial_matrix()
    monkeypatch.setenv(ent.DEV_ENV, "1")
    assert len(Svc().commercial_matrix()["rows"]) == len(cat.load().features)


def test_approved_at_must_be_a_real_date():
    data = cat.load()
    good = {"approved_by": "owner", "approved_at": "2026-12-11", "decision_ref": "cmsg_1"}
    assert cat.approval_problems(good) == []
    assert cat.approval_problems({**good, "approved_at": "2026-13-99"})
    assert data.mode == "community_preview"
