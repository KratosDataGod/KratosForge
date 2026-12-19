"""WR-1006: when IT's policy sets the catalogs this PC sends lineage to (lineage_hosts), a run to another catalog
says IT sets them and offers no Allow, and Allow itself says the same instead of failing on the setting."""
import pytest

from fabric_desktop import app_settings
from fabric_desktop.meta import lineage_push
from tests.test_lineage_push import URL, Catalog, run, set_policy, set_url, svc, this_pc  # noqa: F401  # fixtures


def it_sets(tmp_path, monkeypatch, hosts):
    set_policy(tmp_path, lineage_hosts=hosts)
    # A policy file the person could change is ignored for lineage_hosts (WR-446); here it stands for an admin-only one.
    monkeypatch.setattr(app_settings, "policy_file_untrusted", lambda: None)
    assert app_settings.load()["lineage_hosts"]["source"] == "policy"


def test_a_catalog_it_hasn_t_listed_is_never_posted_to_and_no_allow_is_offered(svc, monkeypatch, tmp_path):
    it_sets(tmp_path, monkeypatch, ["approved.example"])
    set_url(svc, URL)
    catalog = Catalog()
    results = run(svc, monkeypatch, catalog)
    assert catalog.posts == [] and all(r["status"] == "ok" for r in results)
    assert not any("lineage_host" in r for r in results)  # the app offers Allow only for a lineage_host
    said = {r["lineage_message"] for r in results}
    assert len(said) == 1
    msg = said.pop()
    assert msg.startswith("lineage.example isn't one of the catalogs your organization lets this PC send lineage to, "
                          "so nothing was sent. Ask IT to change lineage_hosts in ")
    assert "Allow" not in msg


def test_allow_says_it_sets_the_catalogs_and_changes_nothing(monkeypatch, tmp_path):
    it_sets(tmp_path, monkeypatch, ["approved.example"])
    with pytest.raises(ValueError, match="^Your organization sets the catalogs this PC sends lineage to, so one can't "
                                         "be added here. Ask IT to change lineage_hosts in "):
        lineage_push.allow_host("lineage.example")
    assert app_settings.value("lineage_hosts") == ["approved.example"]


def test_a_catalog_it_has_listed_is_sent_to(svc, monkeypatch, tmp_path):
    it_sets(tmp_path, monkeypatch, ["lineage.example"])
    set_url(svc, URL)
    results = run(svc, monkeypatch, Catalog())
    assert {r["lineage"] for r in results} == {"sent"}


def test_it_turning_sending_off_still_wins_over_its_own_list(svc, monkeypatch, tmp_path):
    set_policy(tmp_path, lineage_hosts=["lineage.example"], allow_lineage_send=False)
    monkeypatch.setattr(app_settings, "policy_file_untrusted", lambda: None)
    set_url(svc, URL)
    catalog = Catalog()
    results = run(svc, monkeypatch, catalog)
    assert catalog.posts == [] and {r["lineage_message"] for r in results} == {lineage_push.OFF_BY_POLICY}
    with pytest.raises(ValueError, match="policy turns off sending lineage"):
        lineage_push.allow_host("lineage.example")


def test_without_it_s_list_the_person_s_own_allow_still_works(svc, monkeypatch):
    assert app_settings.load()["lineage_hosts"]["source"] != "policy"
    assert lineage_push.allow_host("new.example") == ["lineage.example", "new.example"]



def test_a_list_from_a_policy_file_the_person_could_change_is_ignored_and_allow_still_works(svc, monkeypatch, tmp_path):
    set_policy(tmp_path, lineage_hosts=["approved.example"])
    monkeypatch.setattr(app_settings, "policy_file_untrusted", lambda: "the person can change it")
    assert app_settings.load()["lineage_hosts"]["source"] != "policy"
    set_url(svc, URL)
    app_settings.save({"lineage_hosts": []})
    results = run(svc, monkeypatch, Catalog())
    assert {r["lineage_host"] for r in results} == {"lineage.example"}  # Allow is offered
    assert lineage_push.allow_host("lineage.example") == ["lineage.example"]
