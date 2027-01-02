"""Commercial foundation (WR-900..903): catalog rules, inventory coverage, entitlements and licence states."""

from __future__ import annotations

import copy
import datetime as dt
import itertools
import json
from pathlib import Path

import pytest

from fabric_desktop.commercial import catalog as cat
from fabric_desktop.commercial import entitlements as ent
from fabric_desktop.commercial import licence as lic
from fabric_desktop.commercial.__main__ import main as cli_main

REPO = Path(__file__).resolve().parents[2]
INVENTORY = REPO / "docs" / "product" / "FEATURE_INVENTORY.json"
NOW = dt.datetime(2026, 12, 11, 12, tzinfo=dt.timezone.utc)


def raw() -> dict:
    return json.loads(cat.CATALOG_PATH.read_text(encoding="utf-8"))


def built(data: dict) -> cat.Catalog:
    return cat.from_dict(data)


# ---- the shipped catalog -------------------------------------------------------------------------------

def test_shipped_catalog_is_consistent():
    assert cat.validate(raw()) == []
    assert cat.load().mode == "community_preview"
    assert cat.load().commercial_mode_approval is None


def test_every_inventory_feature_is_in_exactly_one_commercial_feature():
    """Acceptance 1: every capability the evidence-based inventory knows is in the registry, once."""
    inventory = {f["id"]: f for f in json.loads(INVENTORY.read_text(encoding="utf-8"))["features"]}
    refs = [ref for f in cat.load().features for ref in f.inventory]
    assert sorted(set(refs)) == sorted(inventory), "map new FEAT- ids in commercial/catalog.json"
    assert len(refs) == len(set(refs))


def test_status_agrees_with_the_inventory():
    """A capability is planned only when none of its inventory rows is built, and implemented only when all are."""
    inventory = {f["id"]: f["status"] for f in json.loads(INVENTORY.read_text(encoding="utf-8"))["features"]}
    for feature in cat.load().features:
        if not feature.inventory:
            continue
        statuses = {inventory[ref] for ref in feature.inventory}
        built_rows = statuses - {"Planned", "Missing"}
        if feature.status == "planned":
            assert not built_rows, feature.id
        else:
            assert built_rows, feature.id
        if feature.status == "implemented":
            assert built_rows == {"Implemented"}, feature.id


def test_source_paths_exist():
    for feature in cat.load().features:
        for path in (*feature.source, *feature.docs):
            assert (REPO / path).exists(), f"{feature.id}: {path}"


def test_training_is_free():
    """Chris, 2026-12-11: training is part of the free edition. Only the organization dashboard, and Academy
    Plus's certificates and coaching (his card tap, 2026-12-11), are not training."""
    not_training = {"academy.enterprise.learning_dashboard", "academy.certificates.completion", "academy.coaching.sessions"}
    for feature in cat.load().features:
        if feature.family == "academy" and feature.id not in not_training:
            assert "community" in (*feature.editions, *feature.planned_editions), feature.id


def test_chris_concept_mockup_rows_are_in_the_registry():
    """The 14 rows of the Product Edition Manager concept (2026-12-11) each have a registry capability."""
    rows = ["professional.notebooks.local_execution", "academy.dp700.training", "academy.practice_exams.advanced",
            "professional.notebooks.premium_templates", "professional.semantic_models.advanced_validation",
            "professional.fabric_apps.builder", "professional.savings.personal", "enterprise.assets.shared_team",
            "enterprise.savings.central_tracking", "academy.enterprise.learning_dashboard",
            "enterprise.capacity.optimization", "enterprise.governance.policies",
            "enterprise.metadata.business_key_registry", "enterprise.shared_assets.reference_data"]
    catalog = cat.load()
    assert all(catalog.feature(r) for r in rows)


def test_nothing_is_sold_as_ready_yet():
    """Acceptance 10 + 'do not sell experimental functionality': no feature is commercially ready without evidence."""
    sellable = {r["id"] for r in cat.load().readiness_classes if r["sellable"]}
    assert not [f.id for f in cat.load().features if f.readiness in sellable]


def test_academy_plus_is_certificates_and_coaching():
    """Chris, 2026-12-11. Certificates are built as Experimental (WR-1242); coaching is still a concept."""
    catalog = cat.load()
    own = {f.id for f in catalog.features if "academy_plus" in f.editions and "community" not in f.editions}
    planned = {f.id for f in catalog.features if "academy_plus" in f.planned_editions and "community" not in f.planned_editions}
    assert own == {"academy.certificates.completion"} and planned == {"academy.coaching.sessions"}
    assert catalog.feature("academy.certificates.completion").readiness == "experimental"


# PF-23 (persona audit 2026-12-27): before any paid edition is shown, no edition may offer a capability that
# isn't at least Preview-built, and each paid edition needs at least one built reason to buy it.
PAID_LADDER = ["community", "academy_plus", "professional", "team", "enterprise"]
# Academy Plus has nothing out of Experimental of its own yet: certificates are Experimental until their
# service is set up, and coaching is a concept. It stays a known gap until then.
NO_BUILT_REASON_YET = {"academy_plus"}


def test_no_edition_offers_a_concept():
    catalog = cat.load()
    assert not [f.id for f in catalog.features if f.readiness == "concept" and f.editions]
    assert catalog.compare("community", "team")["planned"], "concepts still show apart as planned"
    assert not [f for fam in catalog.compare("community", "team")["adds"].values() for f in fam if f["readiness"] == "concept"]


def test_each_paid_edition_has_a_built_reason_to_buy():
    catalog = cat.load()
    for lower, edition in itertools.pairwise(PAID_LADDER):
        built = [f.id for f in catalog.features if edition in f.editions and lower not in f.editions
                 and f.implemented and f.readiness not in ("concept", "experimental")]
        if edition in NO_BUILT_REASON_YET:
            assert not built, f"{edition} now has a built reason to buy: drop it from NO_BUILT_REASON_YET"
        else:
            assert built, f"{edition} offers nothing built over {lower}"


def test_every_price_is_a_hypothesis():
    catalog = cat.load()
    for priced in (*catalog.editions, *catalog.plans):
        assert priced["price"]["status"] == "hypothesis"


def test_founding_forger_is_an_attribute_not_a_rank():
    catalog = cat.load()
    assert [a["id"] for a in catalog.membership_attributes] == ["founding_forger"]
    assert "never a rank" in catalog.membership_attributes[0]["note"].lower()
    ranks = (REPO / "sidecar" / "fabric_desktop" / "ranks.py").read_text(encoding="utf-8").lower()
    assert "founding" not in ranks


# ---- validation rules ----------------------------------------------------------------------------------

@pytest.mark.parametrize("change, message", [
    (lambda d: d.update(operating_mode="commercial"), "needs a recorded product owner approval"),
    (lambda d: d.update(operating_mode="paywall"), "operating_mode must be"),
    (lambda d: d["editions"][2]["price"].update(status="approved"), "stay hypotheses"),
    (lambda d: d["plans"][0].update(edition="gold"), "unknown edition 'gold'"),
    (lambda d: d["features"].append(copy.deepcopy(d["features"][0])), "listed twice"),
    (lambda d: d["features"][0].update(id="Platform.Shell"), "family.area.capability"),
    (lambda d: d["features"][0].update(id="academy.shell.core"), "must start with its family"),
    (lambda d: d["features"][0].update(family="games"), "unknown family"),
    (lambda d: d["features"][0].update(status="done"), "status must be"),
    (lambda d: d["features"][0].update(readiness="ga"), "unknown readiness"),
    (lambda d: d["features"][0].update(readiness="enterprise_ready"), "needs evidence for"),
    (lambda d: d["features"][0].update(editions=["community"]), "belong to every edition"),
    (lambda d: d["features"][0].update(editions=[*d["features"][0]["editions"], "gold"]), "unknown edition 'gold'"),
    (lambda d: d["features"][0].update(platforms=["mainframe"]), "unknown platform"),
    (lambda d: d["features"][0].update(inventory=["SHL-01"]), "not a FEAT- id"),
    (lambda d: d["features"][0].update(inventory=[], source=[]), "needs inventory ids or source"),
    (lambda d: d["features"][0].update(owner=""), "owning lane"),
    (lambda d: d["features"][0].update(trial=365), "1 to 90 days"),
    (lambda d: d["features"][0].update(depends_on=["platform.none.here"]), "depends on unknown"),
    (lambda d: next(f for f in d["features"] if f["readiness"] == "concept").update(editions=["enterprise"]),
     "concept capability can't be in an edition"),
    (lambda d: d["features"][0].update(planned_editions=["team"]), "only a concept capability has planned_editions"),
    (lambda d: next(f for f in d["features"] if f["readiness"] == "concept").update(planned_editions=["gold"]),
     "unknown edition 'gold'"),
])
def test_validate_refuses(change, message):
    data = raw()
    change(data)
    problems = cat.validate(data)
    assert any(message in p for p in problems), problems
    with pytest.raises(cat.CatalogError):
        cat.from_dict(data)


def test_planned_capability_cannot_claim_preview():
    data = raw()
    planned = next(f for f in data["features"] if f["status"] == "planned")
    planned["readiness"] = "public_preview"
    assert any("planned capability" in p for p in cat.validate(data))


def test_sellable_readiness_with_full_evidence_is_accepted():
    data = raw()
    row = next(f for f in data["features"] if f["id"] == "professional.sql.development")
    row["readiness"] = "commercially_ready"
    row["readiness_evidence"] = {c: "evidence link" for c in data["readiness_criteria"]}
    assert cat.validate(data) == []


def test_edition_assignment_changes_without_code():
    """Acceptance 3: moving a capability between editions is a catalog edit."""
    data = raw()
    row = next(f for f in data["features"] if f["id"] == "professional.debugging.notebook_debugger")
    row["editions"] = ["community", "academy_plus", "professional", "team", "enterprise"]
    edited = built(data)
    assert ent.Entitlements(edited, None, mode="development", now=NOW).check(row["id"]).entitled


# ---- matrix and comparison -----------------------------------------------------------------------------

def test_matrix_covers_every_feature_and_edition():
    matrix = cat.load().matrix()
    assert matrix["editions"] == ["community", "academy_plus", "professional", "team", "enterprise"]
    assert len(matrix["rows"]) == len(cat.load().features)
    assert matrix["totals"]["enterprise"] >= matrix["totals"]["team"] >= matrix["totals"]["professional"]


def test_compare_lists_what_an_upgrade_adds():
    comparison = cat.load().compare("community", "professional")
    added = {f["id"] for items in comparison["adds"].values() for f in items}
    assert "professional.debugging.notebook_debugger" in added
    assert "platform.shell.core" not in added
    assert comparison["lacks"] == {}
    with pytest.raises(KeyError):
        cat.load().compare("community", "gold")


# ---- licence states ------------------------------------------------------------------------------------

def days(n: int) -> dt.timedelta:
    return dt.timedelta(days=n)


@pytest.mark.parametrize("licence, expected", [
    (None, "none"),
    (lic.Licence("professional", ends=NOW + days(10)), "active"),
    (lic.Licence("professional", ends=None), "active"),
    (lic.Licence("professional", trial=True, ends=NOW + days(3)), "trial"),
    (lic.Licence("professional", ends=NOW - days(5)), "grace"),
    (lic.Licence("professional", ends=NOW - days(31)), "expired"),
    (lic.Licence("professional", ends=NOW - days(1), grace_days=0), "expired"),
    (lic.Licence("professional", revoked=True), "revoked"),
    (lic.Licence("professional", starts=NOW + days(1)), "none"),
    (lic.Licence("professional", last_validated=NOW - days(45)), "grace"),
    (lic.Licence("professional", last_validated=NOW - days(5)), "active"),
    (lic.Licence("professional", last_validated=NOW - days(61)), "expired"),
    (lic.Licence("professional", last_validated=NOW - days(31), grace_days=0), "expired"),
])
def test_licence_state(licence, expected):
    assert lic.state(licence, NOW) == expected


def test_naive_times_read_as_utc():
    licence = lic.Licence("team", ends=dt.datetime(2026, 12, 12))
    assert lic.state(licence, dt.datetime(2026, 12, 11)) == "active"


def test_expired_licence_falls_back_to_community_and_summary_has_no_secrets():
    expired = lic.Licence("team", ends=NOW - days(60), organization="Contoso", attributes=("founding_forger",))
    assert lic.effective_edition(expired, NOW) == "community"
    summary = lic.summary(expired, NOW)
    assert summary["state"] == "expired" and summary["edition"] == "community"
    assert set(summary) == {"state", "edition", "kind", "plan", "seats", "organization", "attributes", "ends", "perpetual"}
    grace = lic.summary(lic.Licence("team", ends=NOW - days(1)), NOW)
    assert grace["grace_ends"].startswith("2027-01-09") and grace["reconnect"] is False
    offline = lic.summary(lic.Licence("team", last_validated=NOW - days(40)), NOW)
    assert offline["state"] == "grace" and offline["reconnect"] is True
    assert offline["grace_ends"].startswith("2026-12-31")
    active = lic.summary(lic.Licence("team", last_validated=NOW - days(5)), NOW)
    assert active["state"] == "active" and active["offline_until"] == (NOW + days(25)).isoformat()
    assert "offline_until" not in offline and "offline_until" not in lic.summary(lic.Licence("team"), NOW)


def test_licences_differing_only_in_validation_are_different():
    assert lic.Licence("team", last_validated=NOW) != lic.Licence("team")


# ---- entitlements --------------------------------------------------------------------------------------

def test_default_mode_is_community_preview():
    assert ent.resolve_mode(cat.load(), {}) == "community_preview"
    assert ent.resolve_mode(cat.load(), {ent.DEV_ENV: "1"}) == "development"
    assert ent.resolve_mode(cat.load(), {ent.DEV_ENV: "true"}) == "community_preview"


def test_community_preview_never_takes_anything_away():
    """Acceptance 6 + 13: every built capability stays usable with no licence, an expired one or a revoked one."""
    catalog = cat.load()
    for licence in (None, lic.Licence("team", ends=NOW - days(90)), lic.Licence("enterprise", revoked=True)):
        service = ent.Entitlements(catalog, licence, mode="community_preview", now=NOW)
        for feature in catalog.features:
            decision = service.check(feature.id)
            assert decision.allowed == feature.implemented, feature.id


def test_preview_reports_what_an_edition_would_include():
    decision = ent.Entitlements(cat.load(), None, mode="community_preview", now=NOW).check("enterprise.capacity.optimization")
    assert decision.allowed and not decision.entitled
    assert decision.code == "preview_not_included"
    assert decision.included_in == ("enterprise",)
    assert "Community Preview" in decision.reason and "Enterprise" in decision.reason


def test_commercial_mode_is_refused_without_approval():
    with pytest.raises(ent.CommercialModeNotApproved):
        ent.Entitlements(cat.load(), mode="commercial")
    data = raw()
    data["operating_mode"] = "commercial"
    with pytest.raises(cat.CatalogError):
        cat.from_dict(data)


def approved_catalog() -> cat.Catalog:
    data = raw()
    data["operating_mode"] = "commercial"
    data["commercial_mode_approval"] = {"approved_by": "product owner", "approved_at": "2026-12-11",
                                        "decision_ref": "cmsg_example"}
    return cat.from_dict(data)


def test_commercial_mode_gates_only_paid_capabilities_and_never_own_work():
    catalog = approved_catalog()
    community = ent.Entitlements(catalog, None, now=NOW, environ={ent.DEV_ENV: "1"})
    assert community.mode == "commercial"  # the dev variable can't override Commercial Mode
    assert community.check("professional.notebooks.local_execution").allowed
    assert community.check("platform.data.own_work").allowed
    blocked = community.check("enterprise.capacity.optimization")
    assert not blocked.allowed and blocked.code == "not_entitled"
    assert ent.Entitlements(catalog, lic.Licence("enterprise", ends=NOW + days(1)), now=NOW).allowed("enterprise.capacity.optimization")
    assert ent.Entitlements(catalog, lic.Licence("enterprise", ends=NOW - days(10)), now=NOW).allowed("enterprise.capacity.optimization")
    assert not ent.Entitlements(catalog, lic.Licence("enterprise", ends=NOW - days(40)), now=NOW).allowed("enterprise.capacity.optimization")
    for licence in (None, lic.Licence("team", revoked=True)):
        service = ent.Entitlements(catalog, licence, now=NOW)
        for feature in catalog.features:
            if feature.always_available and feature.implemented:
                assert service.allowed(feature.id), feature.id


@pytest.mark.parametrize("approval", [
    {"x": 1}, True, "yes", {}, {"approved_by": "owner", "approved_at": "2026-12-11"},
    {"approved_by": "TBD", "approved_at": "2026-12-11", "decision_ref": "cmsg_1"},
    {"approved_by": "owner", "approved_at": "  ", "decision_ref": "cmsg_1"},
    {"approved_by": "owner", "approved_at": "tomorrow", "decision_ref": "cmsg_1"},
    {"approved_by": "owner", "approved_at": "2026-12-11", "decision_ref": 7},
    {"approved_by": "owner", "approved_at": "2026-12-11", "decision_ref": "pending"},
])
def test_commercial_mode_needs_a_named_approval(approval):
    """Security nit on #3880: any truthy value must not count as the product owner's approval."""
    data = raw()
    data["operating_mode"] = "commercial"
    data["commercial_mode_approval"] = approval
    assert any("commercial_mode_approval" in p for p in cat.validate(data))
    with pytest.raises(cat.CatalogError):
        cat.from_dict(data)
    forged = cat.from_dict(raw())
    object.__setattr__(forged, "mode", "commercial")
    object.__setattr__(forged, "commercial_mode_approval", approval)
    with pytest.raises(ent.CommercialModeNotApproved):
        ent.resolve_mode(forged, {})
    with pytest.raises(ent.CommercialModeNotApproved):
        ent.Entitlements(forged, mode="commercial")


def test_feature_entitlement_on_top_of_an_edition():
    catalog = approved_catalog()
    licence = lic.Licence("professional", ends=NOW + days(5), features=("enterprise.capacity.optimization",))
    assert ent.Entitlements(catalog, licence, now=NOW).allowed("enterprise.capacity.optimization")
    lapsed = lic.Licence("professional", ends=NOW - days(40), features=("enterprise.capacity.optimization",))
    assert not ent.Entitlements(catalog, lapsed, now=NOW).allowed("enterprise.capacity.optimization")


def test_unknown_feature_is_allowed_in_preview_and_refused_in_commercial():
    preview = ent.Entitlements(cat.load(), mode="community_preview", now=NOW).check("professional.not.a_feature")
    assert preview.allowed and preview.code == "unknown"
    assert not ent.Entitlements(approved_catalog(), now=NOW).check("professional.not.a_feature").allowed


def test_planned_and_incompatible_capabilities():
    service = ent.Entitlements(cat.load(), mode="community_preview", now=NOW)
    planned = service.check("marketplace.assets.purchase")
    assert not planned.allowed and planned.code == "not_built"
    wrong = service.check("professional.warehouse.development", platform="snowflake")
    assert not wrong.allowed and wrong.code == "not_on_platform"
    assert service.check("professional.warehouse.development", platform="fabric").allowed


def test_simulation_is_development_only_and_covers_every_edition():
    """Acceptance 4: a developer can simulate every proposed edition and licence state."""
    catalog = cat.load()
    with pytest.raises(PermissionError):
        ent.Entitlements(catalog, mode="community_preview", now=NOW).simulate("team")
    dev = ent.Entitlements(catalog, mode="development", now=NOW)
    totals = catalog.matrix()["totals"]
    for edition in catalog.edition_ids():
        sim = dev.simulate(edition)
        assert sim.edition == edition
        assert sim.status()["features"]["included"] >= sum(
            1 for f in catalog.features if edition in f.editions and f.implemented)
        assert sum(1 for f in catalog.features if sim.check(f.id).entitled) == totals[edition] or edition == "community"
    expired = dev.simulate(licence=lic.Licence("team", ends=NOW - days(60)))
    assert expired.edition == "community" and expired.status()["licence"]["state"] == "expired"
    with pytest.raises(KeyError):
        dev.simulate("gold")


def test_status_counts():
    status = ent.Entitlements(cat.load(), mode="community_preview", now=NOW).status()
    assert status["mode"] == "community_preview"
    assert status["licence"] == {"state": "none", "edition": "community"}
    assert sum(status["features"].values()) == len(cat.load().features)


def test_decision_as_dict_and_unknown_mode():
    decision = ent.Entitlements(cat.load(), mode="community_preview", now=NOW).check("platform.shell.core")
    assert decision.as_dict()["code"] == "ok"
    with pytest.raises(ValueError):
        ent.Entitlements(cat.load(), mode="paywall")


def test_feature_as_dict_round_trip():
    feature = cat.load().feature("professional.prove.verification")
    assert feature is not None and feature.as_dict()["trial_days"] == 14


def test_cli(capsys):
    assert cli_main(["check"]) == 0
    assert "consistent" in capsys.readouterr().out
    assert cli_main(["matrix"]) == 0
    assert capsys.readouterr().out.splitlines()[0].startswith("feature | community")
    assert cli_main(["nope"]) == 2


def test_the_package_reads_no_network_or_disk_beyond_its_catalog():
    """Acceptance 14: the commercial package imports nothing that could send data anywhere."""
    folder = REPO / "sidecar" / "fabric_desktop" / "commercial"
    text = "\n".join(p.read_text(encoding="utf-8") for p in folder.glob("*.py"))
    for forbidden in ("requests", "urllib", "http_session", "socket", "fabric_api", "telemetry", "open("):
        assert forbidden not in text, forbidden
