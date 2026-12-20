"""WR-451: when IT's policy sets ``lineage_hosts``, the list is fixed for an agent on the PC too. An agent sends
only to a host on both that list and agent.toml's ``agent.lineage_hosts``; a host only agent.toml lists is
refused, naming the policy, and nothing is posted. Without a policy list the agent keeps to agent.toml alone, and
a list from a source people could change doesn't count as IT's. No network: posts go to a stand-in."""

from __future__ import annotations

import pytest

from fabric_desktop import app_settings
from fabric_desktop.meta import lineage_push
from tests.test_lineage_push import URL, Catalog, set_policy, set_url, svc, this_pc  # noqa: F401

IT_REFUSAL = ("lineage.example isn't one of the catalogs your organization lets this PC send lineage to, "
              "so nothing was sent. ")


@pytest.fixture
def it_trusted(monkeypatch):
    """The policy file reads as one only administrators could have written, as Intune or Group Policy leave it."""
    monkeypatch.setattr(app_settings, "policy_file_untrusted", lambda: None)


def send_as_agent(svc, agent_hosts):
    results = [{"run_id": "r1", "entity": "bronze.customers", "status": "ok"}]
    catalog = Catalog()
    lineage_push.send(svc._project(), "dev", None, results, http=catalog, agent_hosts=agent_hosts)
    return results[0], catalog


def test_a_host_only_agent_toml_lists_is_refused_when_it_sets_the_list(svc, tmp_path, it_trusted):
    set_policy(tmp_path, lineage_hosts=["lineage.contoso.com"])
    set_url(svc, URL)
    result, catalog = send_as_agent(svc, ["lineage.example"])
    assert catalog.posts == []
    assert result["lineage"] == "not sent"
    assert result["lineage_message"].startswith(IT_REFUSAL)
    assert result["lineage_message"].endswith(app_settings.ask_it("lineage_hosts"))
    assert "lineage_host" not in result  # no Allow for an agent, nor for a list IT sets


def test_a_host_on_both_lists_is_sent(svc, tmp_path, it_trusted, monkeypatch):
    set_policy(tmp_path, lineage_hosts=["Lineage.Example"])
    set_url(svc, URL)
    events = {"bronze.customers": {"eventType": "COMPLETE"}}
    monkeypatch.setattr(lineage_push, "_events", lambda *a: events)
    result, catalog = send_as_agent(svc, ["lineage.example"])
    assert result["lineage"] == "sent" and [p["url"] for p in catalog.posts] == [URL]


def test_a_host_on_it_s_list_but_not_agent_toml_s_is_still_refused_by_agent_toml(svc, tmp_path, it_trusted):
    set_policy(tmp_path, lineage_hosts=["lineage.example"])
    set_url(svc, URL)
    result, catalog = send_as_agent(svc, [])
    assert catalog.posts == []
    assert result["lineage_message"].startswith("lineage.example isn't in agent.lineage_hosts in agent.toml")


def test_an_empty_list_from_it_lets_an_agent_send_nowhere(svc, tmp_path, it_trusted):
    set_policy(tmp_path, lineage_hosts=[])
    set_url(svc, URL)
    result, catalog = send_as_agent(svc, ["lineage.example"])
    assert catalog.posts == [] and result["lineage_message"].startswith(IT_REFUSAL)


def test_without_a_policy_list_the_agent_keeps_to_agent_toml(svc, monkeypatch):
    app_settings.save({"lineage_hosts": []})  # this PC's own list doesn't bind an agent
    set_url(svc, URL)
    monkeypatch.setattr(lineage_push, "_events", lambda *a: {"bronze.customers": {}})
    result, catalog = send_as_agent(svc, ["lineage.example"])
    assert result["lineage"] == "sent" and len(catalog.posts) == 1


def test_a_list_from_a_file_people_could_change_is_not_it_s(svc, tmp_path, monkeypatch):
    monkeypatch.setattr(app_settings, "policy_file_untrusted", lambda: "another account can change it")
    set_policy(tmp_path, lineage_hosts=["lineage.contoso.com"])
    set_url(svc, URL)
    monkeypatch.setattr(lineage_push, "_events", lambda *a: {"bronze.customers": {}})
    result, catalog = send_as_agent(svc, ["lineage.example"])
    assert result["lineage"] == "sent" and len(catalog.posts) == 1


def test_policy_off_still_wins_over_both_lists(svc, tmp_path, it_trusted):
    set_policy(tmp_path, allow_lineage_send=False, lineage_hosts=["lineage.example"])
    set_url(svc, URL)
    result, catalog = send_as_agent(svc, ["lineage.example"])
    assert catalog.posts == [] and result["lineage_message"] == lineage_push.OFF_BY_POLICY


def test_the_app_s_own_path_is_unchanged_by_this(svc, tmp_path, it_trusted, monkeypatch):
    set_policy(tmp_path, lineage_hosts=["lineage.example"])
    set_url(svc, URL)
    monkeypatch.setattr(lineage_push, "_events", lambda *a: {"bronze.customers": {}})
    results = [{"run_id": "r1", "entity": "bronze.customers", "status": "ok"}]
    catalog = Catalog()
    lineage_push.send(svc._project(), "dev", None, results, http=catalog)
    assert results[0]["lineage"] == "sent"
