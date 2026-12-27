"""OE-RUN-TWICE: a notebook run by its own schedule and by a scheduled pipeline (opportunities/analyzers.py, OE-011)."""

from __future__ import annotations

import datetime as dt

import pytest

from test_opportunities import NOW, WS, _daily, _nb, _pl, _run

NB = "bbbbbbbb-0000-4000-8000-000000000001"
CODE = ["df = spark.read.table('bronze')\ndf.write.mode('append').saveAsTable('silver')\n"]


def _act(name: str = "Run load", notebook: str = NB, **extra) -> dict:
    tp = {"notebookId": notebook, "workspaceId": WS["id"]} | extra.pop("tp", {})
    return {"name": name, "type": "TridentNotebook", "dependsOn": [], "typeProperties": tp} | extra


def _twice(r: dict) -> list[dict]:
    return [o for o in r["opportunities"] if o["rule"] == "OE-RUN-TWICE"]


def _later(jobs: list[dict], hours: int = 6) -> list[dict]:
    """The same runs, started ``hours`` later: outside the pipeline's runs."""
    def shift(t):
        return (dt.datetime.fromisoformat(t) + dt.timedelta(hours=hours)).isoformat()
    return [j | {"startTimeUtc": shift(j["startTimeUtc"]), "endTimeUtc": shift(j["endTimeUtc"])} for j in jobs]


def _items(activities: list[dict], nb_jobs=None, pl_jobs=None) -> list[tuple]:
    return [(NB, "Notebook", "Load silver", _nb(CODE), _later(_daily(30, 600)) if nb_jobs is None else nb_jobs),
            ("pl1", "DataPipeline", "Nightly", _pl("Nightly", activities), _daily(30, 900) if pl_jobs is None else pl_jobs)]


def test_a_notebook_on_its_own_schedule_and_in_a_scheduled_pipeline_runs_twice():
    (o,) = _twice(_run(_items([_act()])))
    assert o["title"] == "Load silver runs on its own schedule and from scheduled pipeline Nightly"
    assert o["current"] == ("Load silver ran 30 times on its own schedule in the last 30 days, and Nightly, which runs "
                            "it, also ran on a schedule.")
    assert o["next_step"]["label"] == "Open the notebook and pipeline"
    assert o["impact"]["run_seconds_per_month"]["reason"].endswith("between them, and that isn't measured yet.")
    assert (o["category"], o["action"], o["confidence"]) == ("scheduling", "eliminate", "medium")
    assert [a["role"] for a in o["artifacts"]] == ["change", "reads"] and o["affects"] == [NB]
    kinds = [e["kind"] for e in o["evidence"]]
    assert kinds[:3] == ["own_schedule", "run_by_pipeline", "pipeline_schedule"]
    assert o["evidence"][1]["text"] == "Pipeline Nightly runs it in activity Run load"
    # how much is redundant isn't measured: no saving is claimed
    assert o["impact"]["basis"] == "part of the workload" and o["impact"]["realizable"] is False
    assert o["impact"]["run_seconds_per_month"]["value"] is None


def test_no_finding_without_scheduled_runs_on_both_sides_or_an_unread_history():
    assert _twice(_run(_items([_act()], nb_jobs=_later(_daily(30, 600, invoke="Manual"))))) == []
    assert _twice(_run(_items([_act()], pl_jobs=_daily(30, 900, invoke="Manual")))) == []
    assert _twice(_run(_items([_act()], nb_jobs=[]))) == []
    items = _items([_act()])
    items[0] = items[0][:4] + (None,)  # history not read
    assert _twice(_run(items)) == []


def test_an_inactive_activity_or_one_naming_the_notebook_by_expression_doesnt_count():
    assert _twice(_run(_items([_act(state="Inactive")]))) == []
    assert _twice(_run(_items([_act(notebook="@pipeline().parameters.nb")]))) == []
    assert _twice(_run(_items([_act(notebook="cccccccc-0000-4000-8000-000000000009")]))) == []


def test_a_notebook_in_another_workspace_isnt_this_one():
    assert _twice(_run(_items([_act(tp={"workspaceId": "99999999-0000-4000-8000-000000000000"})]))) == []


def test_parameters_or_a_branch_lower_confidence_and_are_named():
    (o,) = _twice(_run(_items([_act(tp={"parameters": {"day": {"value": "1", "type": "string"},
                                                       "table": {"value": "x", "type": "string"}}})])))
    assert o["confidence"] == "low"
    assert o["evidence"][1]["text"] == ("Pipeline Nightly runs it in activity Run load, passing parameters day and "
                                        "table, which may change what it reads or writes")
    branch = {"name": "Check", "type": "IfCondition", "dependsOn": [],
              "typeProperties": {"expression": {"value": "@true", "type": "Expression"}, "ifTrueActivities": [_act()]}}
    (o,) = _twice(_run(_items([branch])))
    assert o["confidence"] == "low"
    assert o["evidence"][1]["text"].endswith(", inside Check, so only when that branch or loop runs")


def test_two_pipelines_running_it_make_one_finding():
    items = _items([_act()]) + [("pl2", "DataPipeline", "Hourly", _pl("Hourly", [_act("Again")]), _daily(30, 60))]
    (o,) = _twice(_run(items))
    assert o["title"] == "Load silver runs on its own schedule and from 2 scheduled pipelines"
    assert o["next_step"]["label"] == "Open the notebook and pipelines"
    assert o["current"].endswith("and 2 pipelines that run it also ran on a schedule.")
    assert [a["name"] for a in o["artifacts"]] == ["Load silver", "Hourly", "Nightly"]


def test_once_is_said_as_once():
    (o,) = _twice(_run(_items([_act()], nb_jobs=_later(_daily(1, 600)))))
    assert o["evidence"][0]["text"] == "Load silver ran once on its own schedule in the last 30 days"


def test_a_notebook_id_given_as_an_expression_object_doesnt_count():
    expr = {"value": "@pipeline().parameters.nb", "type": "Expression"}
    assert _twice(_run(_items([_act(tp={"notebookId": expr})]))) == []
    assert _twice(_run(_items([_act(tp={"workspaceId": expr})]))) == []


def _at(start, minutes: int) -> dict:
    return {"invokeType": "Scheduled", "status": "Completed", "startTimeUtc": start.isoformat(),
            "endTimeUtc": (start + dt.timedelta(minutes=minutes)).isoformat()}


def test_notebook_runs_inside_a_pipeline_run_are_the_pipelines_not_its_own():
    # each day the pipeline runs 02:00-02:30 and the notebook's "scheduled" run starts at 02:05: the
    # pipeline started it, however Fabric labels it, so there's no second schedule
    days = [NOW.replace(hour=2) - dt.timedelta(days=d) for d in range(1, 11)]
    pl = [_at(d, 30) for d in days]
    nb = [_at(d + dt.timedelta(minutes=5), 10) for d in days]
    assert _twice(_run(_items([_act()], nb_jobs=nb, pl_jobs=pl))) == []
    # add 3 runs at 14:00, outside every pipeline run: those are its own schedule's
    nb += [_at(d.replace(hour=14), 10) for d in days[:3]]
    (o,) = _twice(_run(_items([_act()], nb_jobs=nb, pl_jobs=pl)))
    assert o["current"].startswith("Load silver ran 3 times on its own schedule in the last 30 days")
    assert o["evidence"][1]["text"] == ("Another 10 of its scheduled runs started while a pipeline that runs it was "
                                        "running, so they aren't counted as its own.")


def test_a_pipeline_run_still_going_covers_a_notebook_run_after_its_start():
    start = NOW - dt.timedelta(hours=1)
    pl = [{"invokeType": "Scheduled", "status": "InProgress", "startTimeUtc": start.isoformat()}]
    nb = [_at(start + dt.timedelta(minutes=10), 5)]
    assert _twice(_run(_items([_act()], nb_jobs=nb, pl_jobs=pl))) == []


def test_too_many_scheduled_runs_to_attribute_claims_nothing(monkeypatch):
    from fabric_desktop.opportunities import inventory
    monkeypatch.setattr(inventory, "SPANS_MAX", 5)
    assert _twice(_run(_items([_act()]))) == []


def test_run_times_used_to_attribute_runs_arent_kept_in_the_result():
    r = _run(_items([_act()]))
    assert all("scheduled_spans" not in w["runs"] for w in r["workloads"])


def test_run_summary_keeps_scheduled_runs_times_in_order_and_none_past_the_cap(monkeypatch):
    from fabric_desktop.opportunities import inventory
    a, b = NOW - dt.timedelta(hours=5), NOW - dt.timedelta(hours=9)
    jobs = [{"invokeType": "Scheduled", "status": "InProgress", "startTimeUtc": a.isoformat()},
            {"invokeType": "Manual", "status": "Completed", "startTimeUtc": a.isoformat(), "endTimeUtc": NOW.isoformat()},
            _at(b, 30)]
    got = inventory.run_summary(jobs, NOW, 7)["scheduled_spans"]
    assert got == [[b.isoformat(timespec="seconds"), (b + dt.timedelta(minutes=30)).isoformat(timespec="seconds")],
                   [a.isoformat(timespec="seconds"), None]]
    monkeypatch.setattr(inventory, "SPANS_MAX", 1)
    assert inventory.run_summary(jobs, NOW, 7)["scheduled_spans"] is None
    assert inventory.run_summary(None, NOW, 7)["scheduled_spans"] is None


def _pl_run(start, minutes: int) -> dict:
    return _at(start, minutes)


@pytest.mark.parametrize("offset", [0, 30])  # the pipeline run's start, and its end
def test_a_notebook_start_exactly_on_a_pipeline_runs_start_or_end_is_the_pipelines(offset):
    start = NOW - dt.timedelta(days=1)
    nb = [_at(start + dt.timedelta(minutes=offset), 5)]
    assert _twice(_run(_items([_act()], nb_jobs=nb, pl_jobs=[_pl_run(start, 30)]))) == []
    nb = [_at(start + dt.timedelta(minutes=offset + 1 if offset else -1), 5)]  # a minute outside
    assert len(_twice(_run(_items([_act()], nb_jobs=nb, pl_jobs=[_pl_run(start, 30)])))) == 1


def test_a_long_pipeline_run_covers_a_notebook_run_after_a_shorter_run_inside_it_ends():
    start = NOW - dt.timedelta(days=1)
    pl = [_pl_run(start, 120), _pl_run(start + dt.timedelta(minutes=10), 5)]  # 0-120 holds 10-15
    nb = [_at(start + dt.timedelta(minutes=60), 5)]  # after 10-15 ended, inside 0-120
    assert _twice(_run(_items([_act()], nb_jobs=nb, pl_jobs=pl))) == []


def test_too_many_pipeline_runs_to_attribute_claims_nothing(monkeypatch):
    from fabric_desktop.opportunities import inventory
    monkeypatch.setattr(inventory, "SPANS_MAX", 5)
    nb = _later(_daily(5, 600))  # 5 notebook runs fit; the pipeline's 30 don't
    assert _twice(_run(_items([_act()], nb_jobs=nb))) == []
    assert len(_twice(_run(_items([_act()], nb_jobs=nb, pl_jobs=_daily(5, 900))))) == 1
