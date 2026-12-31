"""WR-1012: while Group Policy's lineage_hosts is unknown (its key can't be read, or since WR-456 its value has the
wrong type), the person's own list doesn't stand in for one IT may have fixed: app_settings leaves the setting at its
default and save() refuses to change it. A run in the app then sends nothing and says Group Policy couldn't be read,
with no Allow (allowing couldn't help), as an agent does (WR-454)."""
import pytest

from fabric_desktop import app_settings, registry_policy
from fabric_desktop.meta import lineage_push
from tests.test_lineage_push import URL, Catalog, run, set_url, svc, this_pc  # noqa: F401  # fixtures

SAID = ("Group Policy's lineage hosts can't be read or used just now, so nothing was sent to lineage.example. "
        "The next run tries again. If this keeps happening, ask IT to check the KratosForge policy on this PC.")


def unreadable(monkeypatch, which=frozenset({"lineage_hosts"})):
    monkeypatch.setattr(registry_policy, "read_all", lambda *a, **k: ({}, [], which))


def test_the_person_s_own_list_doesn_t_stand_in_while_group_policy_can_t_be_read(svc, monkeypatch):
    set_url(svc, URL)
    unreadable(monkeypatch)
    assert lineage_push.pc_hosts() == []  # the person allowed it, but their list doesn't apply while it's unknown (WR-456)
    catalog = Catalog()
    results = run(svc, monkeypatch, catalog)
    assert catalog.posts == [] and all(r["status"] == "ok" for r in results)
    assert {r["lineage_message"] for r in results} == {SAID}
    assert {r["lineage"] for r in results} == {"not sent"}
    assert not any("lineage_host" in r for r in results)  # no Allow: allowing can't help while it's unknown


def test_all_of_group_policy_unreadable_counts_too(svc, monkeypatch):
    set_url(svc, URL)
    unreadable(monkeypatch, frozenset({registry_policy.ALL}))
    catalog = Catalog()
    results = run(svc, monkeypatch, catalog)
    assert catalog.posts == [] and {r["lineage_message"] for r in results} == {SAID}
    assert {r["lineage"] for r in results} == {"not sent"}


def test_another_unreadable_list_doesn_t_stop_lineage(svc, monkeypatch):
    set_url(svc, URL)
    unreadable(monkeypatch, frozenset({"allowed_tenants"}))
    results = run(svc, monkeypatch, Catalog())
    assert {r["lineage"] for r in results} == {"sent"}


def test_allow_changes_nothing_while_group_policy_can_t_be_read(monkeypatch):
    unreadable(monkeypatch)
    with pytest.raises(ValueError, match="lineage_hosts can't be changed here until IT fixes it"):
        lineage_push.allow_host("new.example")
    unreadable(monkeypatch, frozenset())  # once Group Policy can be read again, the person's own list is untouched
    assert app_settings.value("lineage_hosts") == ["lineage.example"]


def test_allow_says_so_while_all_of_group_policy_can_t_be_read(monkeypatch):
    unreadable(monkeypatch, frozenset({registry_policy.ALL}))
    with pytest.raises(ValueError, match="Group Policy on this PC couldn't be read"):
        lineage_push.allow_host("new.example")


def test_it_turning_sending_off_is_still_said_first(svc, monkeypatch, tmp_path):
    from tests.test_lineage_push import set_policy
    set_policy(tmp_path, allow_lineage_send=False)
    set_url(svc, URL)
    unreadable(monkeypatch)
    results = run(svc, monkeypatch, Catalog())
    assert {r["lineage_message"] for r in results} == {lineage_push.OFF_BY_POLICY}
