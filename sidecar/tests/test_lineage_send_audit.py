"""WR-450: each run that had lineage events for a catalog adds one ``lineage_send`` line to the audit trail of
the app or agent that ran it: the catalog's host, how many tables' events were sent and how many weren't, and
why not. A policy or host refusal is recorded too; a run with no address, or nothing finished, adds nothing;
and a line that can't be written never fails the run. No network: posts go to a stand-in."""

from __future__ import annotations

import pytest

from fabric_desktop import app_settings
from fabric_desktop.agent import Agent
from fabric_desktop.audit import AuditLog
from fabric_desktop.meta import lineage_push
from tests.test_agent import setup  # noqa: F401 - the agent.toml and sample project fixture
from tests.test_lineage_push import URL, Catalog, ConnectTimeout, run, set_policy, set_url, svc, this_pc  # noqa: F401


def lines(svc):
    return [e for e in svc.audit.entries() if e["action"] == "lineage_send"]


def test_a_run_that_sends_records_the_host_and_counts(svc, monkeypatch):
    set_url(svc, URL)
    results = run(svc, monkeypatch, Catalog())
    [line] = lines(svc)
    assert line["outcome"] == "ok" and "reason" not in line
    assert line["target"] == {"env": "dev", "catalog_host": "lineage.example", "tables": len(results),
                              "sent": len(results), "not_sent": 0, "reasons": []}
    assert line["app"] == "desktop"
    assert svc.audit.verify()["ok"]


def test_a_host_this_pc_did_not_allow_is_recorded_as_not_sent(svc, monkeypatch):
    app_settings.save({"lineage_hosts": []})
    set_url(svc, URL)
    results = run(svc, monkeypatch, Catalog())
    [line] = lines(svc)
    assert line["outcome"] == "error" and line["reason"] == "failed"
    assert line["target"]["catalog_host"] == "lineage.example"
    assert line["target"]["sent"] == 0 and line["target"]["not_sent"] == len(results)
    assert line["target"]["reasons"] == [results[0]["lineage_message"]]
    assert "isn't one of this PC's lineage hosts" in line["target"]["reasons"][0]


def test_a_policy_refusal_is_recorded(svc, monkeypatch, tmp_path):
    set_policy(tmp_path, allow_lineage_send=False)
    set_url(svc, URL)
    catalog = Catalog()
    run(svc, monkeypatch, catalog)
    assert catalog.posts == []
    [line] = lines(svc)
    assert line["outcome"] == "error" and line["target"]["reasons"] == [lineage_push.OFF_BY_POLICY]


def test_an_unreachable_catalog_is_recorded_with_why(svc, monkeypatch):
    set_url(svc, URL)
    results = run(svc, monkeypatch, Catalog(ConnectTimeout()))
    [line] = lines(svc)
    assert line["target"]["sent"] == 0 and line["target"]["not_sent"] == len(results)
    assert line["target"]["reasons"] == ["lineage.example couldn't be reached (ConnectTimeout), so the lineage event wasn't sent."]


def test_some_sent_and_some_not_is_partial():
    trail = Trail()
    project = Project()
    results = [{"run_id": "r1", "entity": "a", "status": "ok", "lineage": "sent", "lineage_message": "x"},
               {"run_id": "r2", "entity": "b", "status": "failed", "lineage": "not sent", "lineage_message": "why"},
               {"run_id": "r3", "entity": "c", "status": "skipped"}]
    lineage_push._record(trail, project, "dev", results)
    [(action, outcome, params, reason)] = trail.lines
    assert (action, outcome, reason) == ("lineage_send", "error", "partial")
    assert params == {"env": "dev", "catalog_host": "lineage.example", "tables": 2, "sent": 1, "not_sent": 1,
                      "reasons": ["why"]}


def test_reasons_are_distinct_and_capped():
    trail = Trail()
    results = [{"lineage": "not sent", "lineage_message": f"reason {i % 8}"} for i in range(30)]
    lineage_push._record(trail, Project(), "dev", results)
    reasons = trail.lines[0][2]["reasons"]
    assert reasons == sorted(set(reasons)) and len(reasons) == lineage_push.MAX_REASONS


@pytest.mark.parametrize("address, results", [
    ("", [{"lineage": "sent"}]),  # no address: nothing was for a catalog
    (URL, []),  # nothing finished
    (URL, [{"run_id": "r1", "entity": "a", "status": "skipped"}]),  # nothing tried
])
def test_nothing_for_a_catalog_records_nothing(address, results):
    trail = Trail()
    lineage_push._record(trail, Project(address), "dev", results)
    assert trail.lines == []


def test_no_address_set_writes_no_line_on_a_real_run(svc, monkeypatch):
    run(svc, monkeypatch, Catalog())
    assert lines(svc) == []


def test_a_line_that_cannot_be_written_never_fails_the_run(svc, monkeypatch, caplog):
    set_url(svc, URL)

    def full(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(AuditLog, "record", full)
    results = run(svc, monkeypatch, Catalog())
    assert results and all(r["lineage"] == "sent" for r in results)
    assert "Couldn't record where run lineage was sent" in caplog.text


def test_the_agent_gives_its_runtime_its_own_audit_trail(setup):  # noqa: F811
    agent = Agent(setup)
    assert agent.runtime.lineage_audit is agent.audit and agent.audit.app == "agent"


def test_an_agent_refusal_goes_to_the_agent_s_trail(tmp_path):
    trail = AuditLog(tmp_path / "audit", app="agent")
    results = [{"run_id": "r1", "entity": "bronze.customers", "status": "ok"}]
    lineage_push.send(Project(), "dev", None, results, http=Catalog(), agent_hosts=[], audit=trail)
    [line] = [e for e in trail.entries() if e["action"] == "lineage_send"]
    assert line["app"] == "agent" and line["target"]["not_sent"] == 1
    assert "isn't in agent.lineage_hosts" in line["target"]["reasons"][0]


class Trail:
    def __init__(self):
        self.lines = []

    def record(self, action, outcome, seconds, params=None, reason=""):
        self.lines.append((action, outcome, params, reason))


class Project:
    def __init__(self, address=URL):
        self.environments = {"dev": {"openlineage_url": address}}
