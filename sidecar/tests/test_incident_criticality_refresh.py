"""An open incident follows the criticality, owner and team its later signals carry (WR-1008, part B).

An incident kept the criticality of the signal that opened it, so a table marked Critical after
it opened (or opened by the agent, which doesn't know the app's assignments) stayed P3, never
escalated by policy, was held by quiet hours and missed critical routes. Signals now say where
their criticality came from (``criticality_source``: "declared" in the entity file, "assigned" in
the app, "" none); an open incident takes a signal's criticality when it isn't empty and its source
ranks at least as high as the stored one (declared > assigned > none). Empty never downgrades."""

import datetime as dt
import json
import pathlib

from fabric_desktop.leases import LocalBackend
from fabric_desktop.workloads import evaluate
from fabric_desktop.workloads.incidents import KEY, IncidentLog
from fabric_desktop.workloads.notify import Outbox, Quiet, Route, Routing, send


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def runs(rid, entity="gold.sales"):
    return [{"entity": entity, "status": "failed", "run_id": rid, "started_at": "2026-12-19T01:00:00+00:00",
             "message": "boom"}]


def sig(rid, spec=None, crit=None, **kw):
    return evaluate.signals("sales", {"gold.sales": spec or {}}, runs(rid), "prod", criticality=crit, **kw)


def _log(tmp_path, clock=None):
    return IncidentLog(LocalBackend(tmp_path), "prod", clock=clock or Clock())


def _raw(tmp_path):
    return LocalBackend(tmp_path).read(KEY).data


def test_signals_say_where_their_criticality_came_from():
    declared = {"objectives": {"criticality": "high"}}
    assert [(s["criticality"], s["criticality_source"]) for s in sig("r1", declared, {"gold.sales": "critical"})] == [("high", "declared")]
    assert [(s["criticality"], s["criticality_source"]) for s in sig("r1", None, {"gold.sales": "critical"})] == [("critical", "assigned")]
    assert [(s["criticality"], s["criticality_source"]) for s in sig("r1")] == [("", "")]


def test_a_new_incident_keeps_the_source(tmp_path):
    log = _log(tmp_path)
    log.sync(sig("r1", None, {"gold.sales": "critical"}), evaluated=True, by="app")
    [inc] = log.active()
    assert (inc["criticality"], inc["criticality_source"], inc["priority"]) == ("critical", "assigned", "P2")


def test_an_incident_the_agent_opened_follows_the_apps_assigned_criticality(tmp_path):
    """The repro: the agent opens it with no criticality; the app's checks know it's critical."""
    clock = Clock()
    log = _log(tmp_path, clock)
    log.sync(sig("r1"), evaluated=True, by="agent a1")
    assert log.active()[0]["priority"] == "P3"
    clock.t += 60
    log.sync(sig("r1", None, {"gold.sales": "critical"}), evaluated=True, by="app")  # same run, new criticality
    [inc] = log.active()
    assert (inc["criticality"], inc["criticality_source"], inc["priority"]) == ("critical", "assigned", "P2")
    assert [(e["what"], e["text"]) for e in inc["events"][-2:]] == [("criticality", "none → critical"),
                                                                     ("priority", "P3 → P2 by policy")]
    for rid in ("r2", "r3"):
        clock.t += 60
        log.sync(sig(rid, None, {"gold.sales": "critical"}), evaluated=True, by="app")
    inc = log.active()[0]
    assert (inc["occurrences"], inc["priority"]) == (3, "P1")
    # The agent's next look, which knows nothing of the assignment, doesn't take it back.
    clock.t += 60
    log.sync(sig("r4"), evaluated=True, by="agent a1")
    inc = log.active()[0]
    assert (inc["criticality"], inc["criticality_source"], inc["priority"]) == ("critical", "assigned", "P1")


def test_an_empty_criticality_never_downgrades_and_writes_nothing(tmp_path):
    clock = Clock()
    log = _log(tmp_path, clock)
    log.sync(sig("r1", None, {"gold.sales": "critical"}), evaluated=True, by="app")
    before = _raw(tmp_path)
    clock.t += 60  # inside SEEN_EVERY: a quiet look writes nothing
    assert log.sync(sig("r1"), evaluated=True, by="agent a1") == []
    assert _raw(tmp_path) == before
    # The same criticality again: nothing either.
    assert log.sync(sig("r1", None, {"gold.sales": "critical"}), evaluated=True, by="app") == []
    assert _raw(tmp_path) == before


def test_a_declared_criticality_outranks_an_assigned_one(tmp_path):
    clock = Clock()
    log = _log(tmp_path, clock)
    log.sync(sig("r1", None, {"gold.sales": "critical"}), evaluated=True, by="app")
    clock.t += 60
    declared = {"objectives": {"criticality": "low"}}
    log.sync(sig("r1", declared), evaluated=True, by="agent a1")  # the entity file now says low
    inc = log.active()[0]
    assert (inc["criticality"], inc["criticality_source"], inc["priority"]) == ("low", "declared", "P4")
    clock.t += 60
    # An assignment ranks below the declaration: it doesn't move it back.
    assert log.sync(sig("r1", None, {"gold.sales": "critical"}), evaluated=True, by="app") == []
    inc = log.active()[0]
    assert (inc["criticality"], inc["criticality_source"]) == ("low", "declared")
    # Another declaration (same rank) does.
    log.sync(sig("r1", {"objectives": {"criticality": "high"}}), evaluated=True, by="agent a1")
    inc = log.active()[0]
    assert (inc["criticality"], inc["criticality_source"], inc["priority"]) == ("high", "declared", "P2")


def test_an_assignment_changed_in_the_app_moves_an_assigned_one(tmp_path):
    log = _log(tmp_path)
    log.sync(sig("r1", None, {"gold.sales": "low"}), evaluated=True, by="app")
    log.sync(sig("r1", None, {"gold.sales": "high"}), evaluated=True, by="app")
    inc = log.active()[0]
    assert (inc["criticality"], inc["criticality_source"], inc["priority"]) == ("high", "assigned", "P2")


def test_a_record_from_before_sources_takes_any_non_empty_criticality(tmp_path):
    log = _log(tmp_path)
    log.sync(sig("r1", None, {"gold.sales": "low"}), evaluated=True, by="app")
    backend = LocalBackend(tmp_path)
    stored = backend.read(KEY)
    doc = json.loads(stored.data)
    del doc["incidents"][0]["criticality_source"]
    assert backend.replace(KEY, json.dumps(doc).encode(), stored.etag)
    log.sync(sig("r1", None, {"gold.sales": "critical"}), evaluated=True, by="app")
    inc = log.active()[0]
    assert (inc["criticality"], inc["criticality_source"]) == ("critical", "assigned")


def test_a_person_set_priority_stays_when_criticality_changes(tmp_path):
    log = _log(tmp_path)
    log.sync(sig("r1"), evaluated=True, by="agent a1")
    inc_id = log.active()[0]["id"]
    log.set_priority(inc_id, "P4", "chris", "known, fix Monday")
    log.sync(sig("r1", None, {"gold.sales": "critical"}), evaluated=True, by="app")
    inc = log.active()[0]
    assert (inc["criticality"], inc["priority"], inc["priority_source"]) == ("critical", "P4", "person")


def test_owner_and_team_follow_non_empty_values_but_not_over_a_person(tmp_path):
    log = _log(tmp_path)
    log.sync(sig("r1"), evaluated=True, by="agent a1")
    log.sync(sig("r1", {"owner": "dana@contoso.com"}, team="Sales data"), evaluated=True, by="app")
    inc = log.active()[0]
    assert (inc["owner"], inc["team"]) == ("dana@contoso.com", "Sales data")
    log.sync(sig("r1"), evaluated=True, by="agent a1")  # empty: kept
    inc = log.active()[0]
    assert (inc["owner"], inc["team"]) == ("dana@contoso.com", "Sales data")
    log.assign(inc["id"], "sam@contoso.com", "chris")
    log.sync(sig("r1", {"owner": "dana@contoso.com"}, team="Sales data"), evaluated=True, by="app")
    assert log.active()[0]["owner"] == "sam@contoso.com"


def _night_send(tmp_path, changes):
    """Send at 02:00 with quiet hours 22-07 (critical exempt) and an on-call route for critical incidents."""
    night = dt.datetime(2026, 12, 19, 2, 0).astimezone()
    posted = []
    routing = Routing([Route("default", "https://x"), Route("oncall", "https://oncall", criticality=("critical",))],
                      Quiet.parse("22:00-07:00"))
    r = send(changes, routing, Outbox(pathlib.Path(tmp_path) / "o.sqlite"), "agent",
             lambda u, t, lines: posted.append(u), now=night)
    return r, posted


def test_an_incident_that_became_critical_goes_on_call_and_isnt_held_by_quiet_hours(tmp_path):
    clock = Clock()
    log = _log(tmp_path / "a", clock)
    log.sync(sig("r1"), evaluated=True, by="agent a1")
    log.sync(sig("r1", None, {"gold.sales": "critical"}), evaluated=True, by="app")
    clock.t += 60
    changes = log.sync([], evaluated=True, by="agent a1")  # its next run was good
    assert [(c["change"], c["incident"]["criticality"]) for c in changes] == [("recovered", "critical")]
    r, posted = _night_send(tmp_path / "a", changes)
    assert r["held"] == 0 and posted == ["https://oncall"]
    # Without the refresh (what happened before): held for the morning, and not on-call.
    log = _log(tmp_path / "b", clock)
    log.sync(sig("r1"), evaluated=True, by="agent a1")
    r, posted = _night_send(tmp_path / "b", log.sync([], evaluated=True, by="agent a1"))
    assert r["held"] == 1 and posted == []
