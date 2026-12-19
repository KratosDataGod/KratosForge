"""WR-453: each workload signal, and the incident it opens, says where its criticality came from: "declared" in
the entity's [objectives], "assigned" on the PC that evaluated, or "declared_only" when an agent evaluated (it has
no app's workloads.sqlite, so it can't see an assignment) and none is declared. The app with no criticality at
all says "". An agent's incident for such a table is marked, so the incident page can say why it has none."""

from __future__ import annotations

import datetime as dt

from fabric_desktop import agent as agent_mod
from fabric_desktop.agent import Agent
from fabric_desktop.mailbox import LocalControl
from fabric_desktop.workloads import evaluate
from fabric_desktop.workloads.incidents import IncidentLog
from fabric_desktop.workloads.notify import Routing

from test_agent import Clock  # noqa: F401
from test_incidents import agent_setup  # noqa: F401 - a fixture

NOW = dt.datetime(2026, 12, 19, 12, tzinfo=dt.timezone.utc)
FAILED = [{"entity": "orders", "status": "failed", "run_id": "r1"}]


def one(spec=None, criticality=None, assigned_seen=True):
    [s] = evaluate.signals("sales", {"orders": spec or {}}, FAILED, "prod", NOW, criticality=criticality,
                           assigned_seen=assigned_seen)
    return s["criticality"], s["criticality_source"]


def test_declared_wins_and_says_so_wherever_it_is_evaluated():
    spec = {"objectives": {"criticality": "critical"}}
    assert one(spec, {"orders": "low"}) == ("critical", "declared")
    assert one(spec, assigned_seen=False) == ("critical", "declared")


def test_an_assignment_the_app_sees_says_assigned():
    assert one(criticality={"orders": "high"}) == ("high", "assigned")


def test_the_app_with_none_says_nothing():
    assert one() == ("", "")


def test_an_agent_with_none_declared_says_declared_only():
    assert one(assigned_seen=False) == ("", "declared_only")


def test_the_incident_keeps_where_its_criticality_came_from(tmp_path):
    log = IncidentLog(LocalControl(tmp_path / "ctl"), "prod", clock=lambda: NOW.timestamp())
    signals = evaluate.signals("sales", {"orders": {}}, FAILED, "prod", NOW, assigned_seen=False)
    [change] = log.sync(signals, evaluated=True, by="agent etl-01")
    assert change["incident"]["criticality"] == "" and change["incident"]["criticality_source"] == "declared_only"
    [stored] = log.list()
    assert stored["criticality_source"] == "declared_only"


def test_a_reported_or_agent_offline_incident_has_no_source(tmp_path):
    log = IncidentLog(LocalControl(tmp_path / "ctl"), "prod", clock=lambda: NOW.timestamp())
    [change] = log.sync([{"kind": "agent_offline", "workload": "agent:etl-01", "name": "etl-01", "title": "t"}],
                        evaluated=True, by="app")
    assert change["incident"]["criticality_source"] == ""


def test_the_agent_evaluates_without_assignments(agent_setup, monkeypatch, tmp_path):  # noqa: F811
    a = Agent(agent_setup, clock=Clock())
    monkeypatch.setattr(a.runtime, "meta_runs", lambda env, limit: [])
    monkeypatch.setattr(a, "_control", lambda env: LocalControl(tmp_path / "ctl"))
    monkeypatch.setattr(a, "incident_routing", lambda: Routing([], None, 0.0, ""))
    seen = []
    real = evaluate.signals

    def spy(*args, **kw):
        seen.append(kw.get("assigned_seen"))
        return real(*args, **kw)
    monkeypatch.setattr(agent_mod.evaluate, "signals", spy)
    a.evaluate_incidents()
    assert seen and set(seen) == {False}
