"""An evaluation sees each table's own runs, however many runs other tables logged since (gap 1).

It once read only the newest 2,000 run-log rows: in a busy project a table whose runs fell
outside that window had no signals, so its open "failed" or "late" incident was resolved as
recovered though nothing had recovered. Now it reads, per table, the rows the signals use, and an
incident for a table with no rows at all in what was read is never taken as recovered."""

import datetime as dt
import types

import pytest

from fabric_desktop.agent import Agent
from fabric_desktop.leases import LocalBackend
from fabric_desktop.meta.store import LocalStore
from fabric_desktop.service import Service
from fabric_desktop.workloads import evaluate, model
from fabric_desktop.workloads.incidents import IncidentLog

from test_agent import Clock
from test_incidents import agent_setup  # noqa: F401 - the fixture

NOW = dt.datetime(2026, 12, 19, 12, 0, tzinfo=dt.timezone.utc)
BUSY = 2100  # more than the 2,000 rows the evaluation used to read


def row(entity, status, run_id, hours_ago, message=""):
    return {"entity": entity, "status": status, "run_id": run_id, "env": "dev", "seconds": 60.0,
            "started_at": (NOW - dt.timedelta(hours=hours_ago)).isoformat(), "message": message}


def busy_rows():
    """BUSY ok runs of 50 other tables, all newer than the failed run of the table under test."""
    return [row(f"silver.busy{i % 50}", "ok", f"b{i}", 40 * i / BUSY) for i in range(BUSY)]


@pytest.fixture
def svc(tmp_path):
    s = Service(root=tmp_path / "app")
    s._auth = types.SimpleNamespace(signed_in_user=lambda: "chris@contoso.com", silent_token=lambda s: None,
                                    fabric_token=lambda: None, storage_token=lambda: None)
    s.meta_init(str(tmp_path / "proj"), "3")
    return s


def _active(log, name):
    return sorted(i["kind"] for i in log.active() if i.get("name") == name)


def test_the_app_keeps_a_failed_table_open_after_2000_newer_runs_of_other_tables(svc):
    project = svc._project()
    name = sorted(project.entities)[0]
    store = svc._store(project, "dev", create=True)
    store.meta_append("run_log", [row(name, "ok", "x1", 72), row(name, "failed", "x2", 48, "boom")])
    svc.incidents_evaluate("dev")
    log = svc._incident_log("dev")
    assert _active(log, name) == ["run_failed"]
    store.meta_append("run_log", busy_rows())
    out = svc.incidents_evaluate("dev")
    assert [c for c in out["changes"] if c["change"] == "recovered"] == []
    assert _active(log, name) == ["run_failed"]


def test_the_agent_keeps_a_failed_table_open_after_2000_newer_runs_of_other_tables(agent_setup):  # noqa: F811
    clock = Clock()
    agent = Agent(agent_setup, clock=clock)
    name = sorted(agent.runtime.entity_names())[0]
    store = LocalStore(agent_setup.project / ".local" / "dev", "dev")
    store.meta_append("run_log", [row(name, "ok", "x1", 72), row(name, "failed", "x2", 48, "boom")])
    agent.evaluate_incidents()
    log = IncidentLog(agent._control("dev"), "dev")
    assert _active(log, name) == ["run_failed"]
    store.meta_append("run_log", busy_rows())
    clock.t += 3600
    changed = agent.evaluate_incidents()
    assert [c for c in changed["dev"] if c["change"] == "recovered"] == []
    assert _active(log, name) == ["run_failed"]


def test_the_rows_read_for_a_table_give_its_failed_and_late_signals(svc):
    """The reader keeps, per table, what evaluate.signals uses: its newest verdicts (enough for the
    success objective's window) and its newest good load, wherever they are in the log."""
    project = svc._project()
    store = svc._store(project, "dev", create=True)
    # gold.daily: last good load 3 days ago, then a failed run 2 days ago, then 2,100 newer runs of other tables.
    store.meta_append("run_log", [row("gold.daily", "ok", "g1", 72), row("gold.daily", "failed", "g2", 48, "boom")]
                      + busy_rows())
    specs = {"gold.daily": {"freshness": {"within_hours": 26, "envs": ["dev"]}}}
    runs = svc.meta_runs_by_entity("dev", evaluate.runs_needed(specs))
    kinds = sorted(s["kind"] for s in evaluate.signals("sales", specs, runs, "dev", now=NOW))
    assert kinds == ["late", "run_failed"]


def test_the_rows_read_cover_a_long_objective_window_and_an_old_good_load(svc):
    project = svc._project()
    store = svc._store(project, "dev", create=True)
    # 30 failures after the last good load: the newest 20 verdicts don't hold it.
    rows = [row("gold.daily", "ok", "g0", 200)] + [row("gold.daily", "failed", f"f{i}", 100 - i) for i in range(30)]
    store.meta_append("run_log", rows + busy_rows())
    specs = {"gold.daily": {"freshness": {"within_hours": 26, "envs": ["dev"]},
                            "objectives": {"success_rate": 90, "runs": 40, "envs": ["dev"]}}}
    runs = svc.meta_runs_by_entity("dev", evaluate.runs_needed(specs))
    mine = [r for r in runs if r["entity"] == "gold.daily"]
    assert [r["run_id"] for r in mine] == [f"f{i}" for i in range(29, -1, -1)] + ["g0"]
    full = svc.meta_runs("dev", len(rows) + BUSY)  # the whole log
    assert evaluate.signals("sales", specs, runs, "dev", now=NOW) == evaluate.signals("sales", specs, full, "dev", now=NOW)


def test_a_table_with_no_rows_read_isnt_taken_as_recovered(tmp_path):
    log = IncidentLog(LocalBackend(tmp_path), "prod")
    specs = {"gold.daily": {}, "silver.other": {}}
    failed = evaluate.signals("sales", specs, [row("gold.daily", "failed", "g2", 48)], "prod", now=NOW)
    log.sync(failed, evaluated=evaluate.WORKLOAD_KINDS, by="t")
    runs = [row("silver.other", "ok", "o1", 1)]  # nothing about gold.daily
    signals = evaluate.signals("sales", specs, runs, "prod", now=NOW)
    changes = log.sync(signals, evaluated=evaluate.WORKLOAD_KINDS, by="t",
                       unseen=evaluate.unseen("sales", specs, runs))
    assert changes == [] and _active(log, "gold.daily") == ["run_failed"]
    # Its next run says it: a good one recovers it.
    runs = [row("gold.daily", "ok", "g3", 0)]
    changes = log.sync(evaluate.signals("sales", specs, runs, "prod", now=NOW), evaluated=evaluate.WORKLOAD_KINDS,
                       by="t", unseen=evaluate.unseen("sales", specs, runs))
    assert [c["change"] for c in changes] == ["recovered"] and _active(log, "gold.daily") == []


def test_unseen_names_the_tables_with_no_rows():
    specs = {"a": {}, "b": {}}
    assert evaluate.unseen("sales", specs, [row("a", "running", "r", 0)]) == {model.meta_id("sales", "b")}


def test_the_rows_read_stop_at_the_window_and_keep_an_older_good_load_and_decision(svc):
    """Behind more failures than the window: the newest row, exactly the newest runs_needed verdicts,
    and the newest ok and needs_decision runs wherever they are; nothing else of that table."""
    project = svc._project()
    store = svc._store(project, "dev", create=True)
    per = evaluate.runs_needed({})
    rows = ([row("gold.daily", "needs_decision", "n0", 300), row("gold.daily", "ok", "g0", 200),
             row("gold.daily", "needs_decision", "n_old", 400)]
            + [row("gold.daily", "failed", f"f{i}", 100 - i) for i in range(per + 5)]
            + [row("gold.daily", "running", "r0", 0)])
    store.meta_append("run_log", rows + busy_rows())
    specs = {"gold.daily": {"freshness": {"within_hours": 26, "envs": ["dev"]}}}
    runs = svc.meta_runs_by_entity("dev", per)
    mine = [r["run_id"] for r in runs if r["entity"] == "gold.daily"]
    newest = [f"f{i}" for i in range(per + 4, 4, -1)]  # the window: f(per+4) .. f5, never f4
    assert mine == ["r0"] + newest + ["g0", "n0"]
    full = svc.meta_runs("dev", len(rows) + BUSY)
    assert evaluate.signals("sales", specs, runs, "dev", now=NOW) == evaluate.signals("sales", specs, full, "dev", now=NOW)


def test_the_app_keeps_an_incident_open_for_a_table_with_no_rows_read(svc, monkeypatch):
    project = svc._project()
    name = sorted(project.entities)[0]
    log = svc._incident_log("dev")
    real = svc.meta_runs_by_entity
    monkeypatch.setattr(svc, "meta_runs_by_entity", lambda env, per: [row(name, "failed", "x2", 48, "boom")])
    svc.incidents_evaluate("dev")
    assert _active(log, name) == ["run_failed"]
    monkeypatch.setattr(svc, "meta_runs_by_entity", real)
    store = svc._store(project, "dev", create=True)
    store.meta_append("run_log", [row("silver.other", "ok", "o1", 1)])  # nothing about this table
    out = svc.incidents_evaluate("dev")
    assert [c for c in out["changes"] if c["change"] == "recovered"] == []
    assert _active(log, name) == ["run_failed"]
