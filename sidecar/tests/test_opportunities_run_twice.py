"""OE-RUN-TWICE: a notebook run by its own schedule and by a scheduled pipeline (opportunities/analyzers.py, OE-011)."""

from __future__ import annotations

from test_opportunities import WS, _daily, _nb, _pl, _run

NB = "bbbbbbbb-0000-4000-8000-000000000001"
CODE = ["df = spark.read.table('bronze')\ndf.write.mode('append').saveAsTable('silver')\n"]


def _act(name: str = "Run load", notebook: str = NB, **extra) -> dict:
    tp = {"notebookId": notebook, "workspaceId": WS["id"]} | extra.pop("tp", {})
    return {"name": name, "type": "TridentNotebook", "dependsOn": [], "typeProperties": tp} | extra


def _twice(r: dict) -> list[dict]:
    return [o for o in r["opportunities"] if o["rule"] == "OE-RUN-TWICE"]


def _items(activities: list[dict], nb_jobs=None, pl_jobs=None) -> list[tuple]:
    return [(NB, "Notebook", "Load silver", _nb(CODE), _daily(30, 600) if nb_jobs is None else nb_jobs),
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
    assert _twice(_run(_items([_act()], nb_jobs=_daily(30, 600, invoke="Manual")))) == []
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
    (o,) = _twice(_run(_items([_act()], nb_jobs=_daily(1, 600))))
    assert o["evidence"][0]["text"] == "Load silver ran once on its own schedule in the last 30 days"
