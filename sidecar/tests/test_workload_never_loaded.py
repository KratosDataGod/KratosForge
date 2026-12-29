"""A promised table that has never loaded where it was promoted is late, once its promise window
has passed since the promise reached that environment (WR-1008, part A).

freshness.status says "never" for a table with no good load, and only "late" opened an incident,
so a promoted table whose schedule never fired was never reported. The reference time is when the
promise reached the environment: the oldest release (meta.entities, written by every promote) of
the newest unbroken run of releases whose entity file promised freshness there."""

import datetime as dt
import types

import pytest

from fabric_desktop.agent import Agent
from fabric_desktop.leases import LocalBackend
from fabric_desktop.meta import freshness
from fabric_desktop.meta.store import LocalStore
from fabric_desktop.service import Service
from fabric_desktop.workloads import evaluate
from fabric_desktop.workloads.incidents import IncidentLog

from test_agent import Clock
from test_incidents import agent_setup  # noqa: F401 - the fixture

NOW = dt.datetime(2026, 12, 19, 12, 0, tzinfo=dt.timezone.utc)
SPEC = {"freshness": {"within_hours": 26, "envs": ["prod"]}}


def ago(hours):
    return (NOW - dt.timedelta(hours=hours)).isoformat()


def _late(sigs):
    return [s for s in sigs if s["kind"] == "late"]


def test_a_never_loaded_table_is_late_once_the_window_passed_since_promotion():
    sigs = evaluate.signals("sales", {"gold.daily": SPEC}, [], "prod", now=NOW, promised_since={"gold.daily": ago(30)})
    [s] = _late(sigs)
    assert s["evidence_id"] == "late:never"
    assert s["title"] == "gold.daily is late in Prod"
    assert "never loaded" in s["text"] and "promised every 26 h" in s["text"]
    assert s["evidence"]["source"] == "freshness promise" and s["evidence"]["last_ok"] is None
    assert s["evidence"]["due_at"] == (NOW - dt.timedelta(hours=4)).astimezone().isoformat()


def test_a_never_loaded_table_inside_its_window_or_without_a_reference_is_not_late():
    assert evaluate.signals("sales", {"gold.daily": SPEC}, [], "prod", now=NOW,
                            promised_since={"gold.daily": ago(20)}) == []
    assert evaluate.signals("sales", {"gold.daily": SPEC}, [], "prod", now=NOW) == []
    # A reference for another table, or one that can't be read, says nothing about this one.
    assert evaluate.signals("sales", {"gold.daily": SPEC}, [], "prod", now=NOW,
                            promised_since={"other": ago(90)}) == []
    assert evaluate.signals("sales", {"gold.daily": SPEC}, [], "prod", now=NOW,
                            promised_since={"gold.daily": "not a time"}) == []


def test_failed_runs_but_no_good_load_is_late_too_and_a_good_load_uses_the_usual_check():
    failed = [{"entity": "gold.daily", "status": "failed", "run_id": "f1", "started_at": ago(2), "message": "boom"}]
    sigs = evaluate.signals("sales", {"gold.daily": SPEC}, failed, "prod", now=NOW, promised_since={"gold.daily": ago(30)})
    assert sorted(s["kind"] for s in sigs) == ["late", "run_failed"]
    assert _late(sigs)[0]["evidence_id"] == "late:never"
    ok = [{"entity": "gold.daily", "status": "ok", "run_id": "o1", "started_at": ago(2), "seconds": 60}]
    assert evaluate.signals("sales", {"gold.daily": SPEC}, ok, "prod", now=NOW, promised_since={"gold.daily": ago(300)}) == []


def test_a_by_promise_is_due_from_the_first_deadline_after_the_day_it_was_promoted():
    local = NOW.astimezone()
    p = {"within_hours": None, "by": "07:00", "envs": ["prod"]}
    promoted = (local - dt.timedelta(days=1)).replace(hour=10, minute=0)  # yesterday 10:00
    before = local.replace(hour=6, minute=0)
    after = local.replace(hour=8, minute=0)
    assert freshness.status(p, [], before, since=promoted.isoformat())["status"] == "never"
    f = freshness.status(p, [], after, since=promoted.isoformat())
    assert f["status"] == "late" and f["reasons"] == ["never loaded here since it was promoted, promised by 07:00 each day"]
    # Promoted today: not due until tomorrow's deadline.
    assert freshness.status(p, [], after, since=local.replace(hour=1).isoformat())["status"] == "never"


def test_the_freshness_report_still_says_never():
    """The report the app shows has no reference time: unchanged."""
    out = freshness.report({"gold.daily": SPEC}, [], ["prod"], now=NOW)
    assert [r["status"] for r in out] == ["never"]


def test_a_never_loaded_late_incident_stays_while_nothing_is_known_and_recovers_on_a_good_load(tmp_path):
    """WR-1007's unseen: the table has no rows, but its late signal is seen, so it opens; an evaluation
    that couldn't read the reference keeps it (no rows: unseen), and its first good load recovers it."""
    log = IncidentLog(LocalBackend(tmp_path), "prod")
    specs = {"gold.daily": SPEC}
    since = {"gold.daily": ago(30)}
    sigs = evaluate.signals("sales", specs, [], "prod", now=NOW, promised_since=since)
    changes = log.sync(sigs, evaluated=evaluate.WORKLOAD_KINDS, by="t", unseen=evaluate.unseen("sales", specs, []))
    assert [(c["change"], c["incident"]["kind"], c["incident"]["evidence_id"]) for c in changes] == [("opened", "late", "late:never")]
    assert log.sync(evaluate.signals("sales", specs, [], "prod", now=NOW), evaluated=evaluate.WORKLOAD_KINDS,
                    by="t", unseen=evaluate.unseen("sales", specs, [])) == []
    assert [i["kind"] for i in log.active()] == ["late"]
    ok = [{"entity": "gold.daily", "status": "ok", "run_id": "o1", "started_at": ago(1), "seconds": 60}]
    changes = log.sync(evaluate.signals("sales", specs, ok, "prod", now=NOW, promised_since=since),
                       evaluated=evaluate.WORKLOAD_KINDS, by="t", unseen=evaluate.unseen("sales", specs, ok))
    assert [c["change"] for c in changes] == ["recovered"] and log.active() == []


# ---- the reference time, read from the environment's releases


@pytest.fixture
def svc(tmp_path):
    s = Service(root=tmp_path / "app")
    s._auth = types.SimpleNamespace(signed_in_user=lambda: "chris@contoso.com", silent_token=lambda s: None,
                                    fabric_token=lambda: None, storage_token=lambda: None)
    s.meta_init(str(tmp_path / "proj"), "3")
    return s


def _promise_dev(path):
    """Give an entity file a 26 h freshness promise in Dev; returns its text."""
    text = freshness.set_promise(path.read_text(encoding="utf-8"), 26, None, ["dev"])
    path.write_text(text, encoding="utf-8")
    return text


def test_promised_since_is_the_start_of_the_newest_unbroken_run_of_releases_with_the_promise(svc):
    project = svc._project()
    name = sorted(project.entities)[0]
    plain = project.entities[name].path.read_text(encoding="utf-8")
    promised = freshness.set_promise(plain, 26, None, ["dev"])
    elsewhere = freshness.set_promise(plain, 26, None, ["prod"])
    store = svc._store(project, "dev", create=True)
    store.meta_append("entities", [
        {"version": "1", "name": name, "config": promised, "at": ago(500)},
        {"version": "2", "name": name, "config": plain, "at": ago(400)},       # promise dropped
        {"version": "3", "name": name, "config": promised, "at": ago(100)},    # and back: counts from here
        {"version": "4", "name": name, "config": promised, "at": ago(50)},
        {"version": "4", "name": "other", "config": elsewhere, "at": ago(50)},  # promised in Prod only
        {"version": "4", "name": "broken", "config": "not [ toml", "at": ago(50)},
    ])
    assert svc.meta_promised_since("dev") == {name: ago(100)}


def test_the_app_opens_a_late_incident_for_a_never_loaded_table(svc):
    project = svc._project()
    name = sorted(project.entities)[0]
    text = _promise_dev(project.entities[name].path)
    store = svc._store(svc._project(), "dev", create=True)
    store.meta_append("entities", [{"version": "1", "name": name, "config": text,
                                    "at": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=30)).isoformat()}])
    svc.incidents_evaluate("dev")
    late = [i for i in svc._incident_log("dev").active() if i.get("name") == name and i["kind"] == "late"]
    assert [i["evidence_id"] for i in late] == ["late:never"]


def test_the_app_keeps_late_incidents_when_the_releases_cant_be_read(svc, monkeypatch):
    project = svc._project()
    name = sorted(project.entities)[0]
    text = _promise_dev(project.entities[name].path)
    store = svc._store(svc._project(), "dev", create=True)
    store.meta_append("entities", [{"version": "1", "name": name, "config": text,
                                    "at": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=30)).isoformat()}])
    # A failed run, so the table has rows (it isn't "unseen") and only the missing reference could recover it.
    store.meta_append("run_log", [{"entity": name, "status": "failed", "run_id": "f1", "env": "dev", "seconds": 1.0,
                                   "started_at": dt.datetime.now(dt.timezone.utc).isoformat(), "message": "boom"}])
    svc.incidents_evaluate("dev")
    assert sorted(i["kind"] for i in svc._incident_log("dev").active() if i.get("name") == name) == ["late", "run_failed"]

    def boom(env):
        raise OSError("can't read meta.entities")
    monkeypatch.setattr(svc, "meta_promised_since", boom)
    out = svc.incidents_evaluate("dev")
    assert [c for c in out["changes"] if c["change"] == "recovered"] == []
    assert sorted(i["kind"] for i in svc._incident_log("dev").active() if i.get("name") == name) == ["late", "run_failed"]


def test_the_agent_opens_a_late_incident_for_a_never_loaded_table(agent_setup):  # noqa: F811
    clock = Clock()
    agent = Agent(agent_setup, clock=clock)
    project = agent.runtime._project()
    name = sorted(project.entities)[0]
    text = _promise_dev(project.entities[name].path)
    store = LocalStore(agent_setup.project / ".local" / "dev", "dev")
    when = dt.datetime.fromtimestamp(clock.t, dt.timezone.utc) - dt.timedelta(hours=30)
    store.meta_append("entities", [{"version": "1", "name": name, "config": text, "at": when.isoformat()}])
    agent.evaluate_incidents()
    late = [i for i in IncidentLog(agent._control("dev"), "dev").active() if i.get("name") == name and i["kind"] == "late"]
    assert [i["evidence_id"] for i in late] == ["late:never"]
