"""WR-454: while Group Policy may set this PC's lineage hosts but that list couldn't be read just now, an agent
sends no run lineage and says why, rather than falling back to agent.toml's list alone (wider than the one IT
may have fixed). When the whole key can't be read, policy's off switch already stops sending. A list that reads
again lets the next run send. No network: posts go to a stand-in."""

from __future__ import annotations

import pytest

from fabric_desktop import registry_policy
from fabric_desktop.meta import lineage_push
from tests.test_lineage_push import URL, Catalog, set_url, svc, this_pc  # noqa: F401

UNREAD = ("Group Policy's lineage hosts couldn't be read just now, so nothing was sent to lineage.example. "
          "The next run tries again. If this keeps happening, ask IT to check the KratosForge policy on this PC.")


@pytest.fixture
def gp(monkeypatch):
    """What Group Policy's key says, and which of its settings couldn't be read."""
    held = {"unknown": frozenset()}
    monkeypatch.setattr(registry_policy, "read_all", lambda reader=None: ({}, [], held["unknown"]))
    return held


def send_as_agent(svc, catalog, agent_hosts=("lineage.example",)):
    results = [{"run_id": "r1", "entity": "bronze.customers", "status": "ok"}]
    lineage_push.send(svc._project(), "dev", None, results, http=catalog, agent_hosts=list(agent_hosts))
    return results[0]


def test_an_unreadable_lineage_hosts_list_stops_an_agent(svc, gp):  # noqa: F811
    gp["unknown"] = frozenset({"lineage_hosts"})
    set_url(svc, URL)
    catalog = Catalog()
    result = send_as_agent(svc, catalog)
    assert catalog.posts == []
    assert result["lineage"] == "not sent" and result["lineage_message"] == UNREAD
    assert "lineage_host" not in result


def test_the_whole_key_unreadable_is_already_off_by_policy(svc, monkeypatch):  # noqa: F811
    def refused():
        raise OSError("access denied")
    monkeypatch.setattr(registry_policy, "_reader", lambda: refused)
    set_url(svc, URL)
    catalog = Catalog()
    result = send_as_agent(svc, catalog)
    assert catalog.posts == [] and result["lineage_message"] == lineage_push.OFF_BY_POLICY


def test_another_unreadable_list_doesnt_stop_lineage(svc, gp, monkeypatch):  # noqa: F811
    gp["unknown"] = frozenset({"allowed_tenants"})
    set_url(svc, URL)
    monkeypatch.setattr(lineage_push, "_events", lambda *a: {"bronze.customers": {}})
    catalog = Catalog()
    assert send_as_agent(svc, catalog)["lineage"] == "sent" and len(catalog.posts) == 1


def test_once_it_reads_again_the_next_run_sends(svc, gp, monkeypatch):  # noqa: F811
    set_url(svc, URL)
    monkeypatch.setattr(lineage_push, "_events", lambda *a: {"bronze.customers": {}})
    gp["unknown"] = frozenset({"lineage_hosts"})
    assert send_as_agent(svc, Catalog())["lineage_message"] == UNREAD
    gp["unknown"] = frozenset()
    catalog = Catalog()
    assert send_as_agent(svc, catalog)["lineage"] == "sent" and len(catalog.posts) == 1


def test_the_app_s_own_path_is_left_as_it_was(svc, gp, monkeypatch):  # noqa: F811
    gp["unknown"] = frozenset({"lineage_hosts"})
    set_url(svc, URL)
    monkeypatch.setattr(lineage_push, "_events", lambda *a: {"bronze.customers": {}})
    results = [{"run_id": "r1", "entity": "bronze.customers", "status": "ok"}]
    lineage_push.send(svc._project(), "dev", None, results, http=Catalog())
    assert results[0]["lineage_message"] != UNREAD
