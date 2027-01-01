"""Settings > Editions engine calls (WR-905) and the always-available View as switcher."""

from __future__ import annotations

import pytest

from fabric_desktop import audit, server
from fabric_desktop.commercial import catalog as cat
from fabric_desktop.commercial import entitlements as ent
from fabric_desktop.commercial_service import METHODS, CommercialMixin


class Svc(CommercialMixin):
    pass


WRITES = {"commercial_licence_add", "commercial_licence_remove"}


def test_methods_are_served_and_only_licence_changes_are_audited():
    assert METHODS <= server.METHODS
    assert METHODS - WRITES <= audit.READ_ONLY
    assert all(audit.audited(m) for m in WRITES)
    # The licence document's text is never written to the audit trail.
    assert audit.target({"content": "{...}"}) == {"content": "(given)"}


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


# ---- Licence (WR-913 screen) ----------------------------------------------------------------------------

import datetime as dt  # noqa: E402
import json  # noqa: E402

from fabric_desktop.commercial import billing  # noqa: E402
from fabric_desktop.commercial import licence_file as lf  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path / "FabricDesktop" / "licence" / "licence.json"


@pytest.fixture()
def issuer(monkeypatch):
    issuer = billing.SandboxIssuer()
    # A real build trusts no key. Here one is trusted under a non-sandbox id, as an approved issuer would be.
    real_id = "kf-test-1"
    monkeypatch.setattr(lf, "TRUSTED_KEYS", {real_id: issuer.public_key()})
    issuer.key_id = real_id
    return issuer


def doc(issuer, **extra) -> str:
    now = dt.datetime.now(dt.timezone.utc)
    return issuer.sign(billing.sandbox_payload("professional", now, **extra)).decode()


def test_no_licence_is_community(home):
    assert Svc().commercial_licence_check() == {"result": "none", "licence": None, "order_ref": None}
    assert Svc().commercial_status()["licence_kept"] is False


def test_an_untrusted_document_is_refused_and_not_kept(home):
    out = Svc().commercial_licence_add(billing.SandboxIssuer().sign(billing.sandbox_payload(
        "professional", dt.datetime.now(dt.timezone.utc))).decode())
    assert out["result"] == "untrusted_key" and out["licence"] is None
    assert not home.exists()


def test_a_valid_document_is_kept_and_changes_the_edition(home, issuer):
    out = Svc().commercial_licence_add(doc(issuer))
    assert out["result"] == "ok" and out["licence"]["edition"] == "professional"
    assert home.exists()
    status = Svc().commercial_status()
    assert status["licence_kept"] and status["licence"]["state"] == "active"
    assert status["licence"]["edition"] == "professional"
    assert Svc().commercial_licence_check()["result"] == "ok"


def test_a_changed_document_is_refused(home, issuer):
    env = json.loads(doc(issuer))
    env["signature"] = lf.b64e(bytes(64))
    assert Svc().commercial_licence_add(json.dumps(env))["result"] == "bad_signature"
    assert not home.exists()


def test_remove_keeps_the_high_water_mark(home, issuer):
    Svc().commercial_licence_add(doc(issuer))
    kept = json.loads(home.read_text())
    assert Svc().commercial_licence_remove()["result"] == "removed"
    after = json.loads(home.read_text())
    assert "document" not in after and after["high_water"] == kept["high_water"]
    assert Svc().commercial_status()["licence"]["state"] == "none"


def test_an_older_document_than_the_high_water_mark_needs_a_correct_clock(home, issuer, monkeypatch):
    Svc().commercial_licence_add(doc(issuer))
    old = doc(issuer, validated_at=(dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=60)).isoformat())
    # The clock is fine, so an older (still signed) document is accepted; the high-water mark doesn't drop.
    high = json.loads(home.read_text())["high_water"]
    assert Svc().commercial_licence_add(old)["result"] == "ok"
    assert json.loads(home.read_text())["high_water"] == high


def test_order_numbers_say_the_service_is_not_set_up(home):
    assert Svc().commercial_licence_order("txn_" + "a" * 26)["result"] == "service_unavailable"
    for bad in ("", "txn_1", "../etc", 7):
        assert Svc().commercial_licence_order(bad)["result"] == "bad_order"


@pytest.mark.parametrize("content", ["", 3, "x" * (lf.MAX_BYTES + 1)])
def test_add_refuses_non_documents(home, content):
    with pytest.raises(ValueError):
        Svc().commercial_licence_add(content)
