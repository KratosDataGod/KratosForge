"""Bugs the workload error-path tests found in the inventory, impact, query and model code, each fixed
with the test that pins it. One malformed record no longer stops the whole list."""

import datetime as dt

import pytest

from fabric_desktop.workloads import impact, model, query
from fabric_desktop.workloads import inventory as inv
from fabric_desktop.workloads.model import HEALTH, HEALTH_LABELS

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def meta(project, **kw):
    args = {
        "version": "v2",
        "impacts": {},
        "env_data": {},
        "freshness": [],
        "pc_schedules": [],
        "fabric_schedules": {},
        "assignments": {},
    } | kw
    return inv.meta_workloads(project, **args)


ENTITY = {
    "name": "orders",
    "owner": "dana",
    "layer": "silver",
    "description": "Orders",
    "schema": "s",
    "table": "t",
}


# Bug 1: a run_log row with an unreadable duration or start time raised, which stopped the whole
# metadata inventory. The row is kept; what can't be read is None.
@pytest.mark.parametrize("seconds", ["abc", [1], float("nan"), float("inf"), 1e20])
def test_a_run_with_a_duration_that_cant_be_read_has_no_end(seconds):
    r = inv.meta_run(
        {"run_id": "r1", "started_at": "2026-11-18T10:00:00Z", "seconds": seconds},
        "prod",
        "s",
    )
    assert (
        r["id"] == "r1"
        and r["started_at"] == "2026-11-18T10:00:00+00:00"
        and r["ended_at"] is None
    )


def test_a_run_whose_end_would_be_past_the_last_date_has_no_end():
    r = inv.meta_run(
        {"started_at": "9999-12-31T23:59:00Z", "seconds": 3600}, "prod", "s"
    )
    assert r["started_at"] == "9999-12-31T23:59:00+00:00" and r["ended_at"] is None


def test_a_run_whose_start_is_before_year_one_in_utc_has_no_start():
    r = inv.meta_run(
        {"run_id": "r1", "started_at": "0001-01-01T00:00:00+01:00"}, "prod", "s"
    )
    assert r["id"] == "r1" and r["started_at"] is None and r["ended_at"] is None


@pytest.mark.parametrize("started", [1e20, -1e20, float("nan"), float("inf")])
def test_a_run_with_a_numeric_start_that_isnt_a_date_has_no_start_or_end(started):
    r = inv.meta_run({"started_at": started, "seconds": 5}, "prod", "s")
    assert r["started_at"] is None and r["ended_at"] is None


@pytest.mark.parametrize("exc", [ValueError, OverflowError, OSError])
def test_a_start_time_the_platform_refuses_to_convert_is_none(monkeypatch, exc):
    class Refusing(dt.datetime):
        @classmethod
        def fromtimestamp(cls, *a, **k):
            raise exc(
                22, "Invalid argument"
            )  # what Windows raises for a negative epoch

    monkeypatch.setattr(model.dt, "datetime", Refusing)
    assert model.parse_time(-5) is None


def test_one_bad_run_doesnt_stop_the_entitys_other_runs():
    runs = [
        {
            "entity": "orders",
            "run_id": "bad",
            "started_at": "2026-11-18T10:00:00Z",
            "seconds": "abc",
        },
        {
            "entity": "orders",
            "run_id": "good",
            "started_at": "2026-11-18T11:00:00Z",
            "seconds": 60,
        },
    ]
    [w] = meta(
        {"project": {"name": "sales"}, "entities": [ENTITY]},
        env_data={"dev": {"configured": True, "runs": runs}},
    )
    assert [r["id"] for r in w["runs"]] == ["good", "bad"]


# Bug 2: an entity whose owner or description isn't text (None from an empty TOML key, or a number)
# raised in the search text.
@pytest.mark.parametrize("value", [None, 5])
def test_an_entity_owner_or_description_that_isnt_text_is_still_searchable(value):
    [w] = meta(
        {
            "project": {"name": "sales"},
            "entities": [ENTITY | {"owner": value, "description": value}],
        }
    )
    expected = "" if value is None else "5"
    assert w["search"] == f"orders sales  {expected} silver {expected}"


# Bug 3: grouping by environment raised for an environment other than dev, test or prod.
def _w(name, envs):
    return {
        "id": name,
        "name": name,
        "kind": "notebook",
        "kind_label": "Notebook",
        "group": {"id": "p", "label": "p"},
        "health": "healthy",
        "health_label": HEALTH_LABELS["healthy"],
        "health_rank": HEALTH.index("healthy"),
        "readiness": {"state": "ready"},
        "unowned": True,
        "partial": False,
        "capabilities": [],
        "findings": [],
        "owners": {},
        "deployments": [
            {
                "env": e,
                "env_label": e,
                "location": {"kind": "this_pc", "label": "This PC"},
            }
            for e in envs
        ],
    }


def test_grouping_by_environment_names_an_unknown_environment_by_itself():
    page = query.select([_w("a", ["qa"]), _w("b", ["qa", "prod"])], group="environment")
    assert {g["id"]: g["label"] for g in page["groups"]} == {
        "env:qa": "Qa",
        "env:prod": "Reaches Prod",
    }


# Bug 4: impact split a metadata id at its first colon after the project, model.parse_id at its last,
# so an id with a colon in it meant a different entity in each.
def test_impact_reads_a_metadata_id_the_same_way_as_the_model():
    wid = "meta:p:e:x"
    parsed = model.parse_id(wid)
    assert (
        impact.workload_entity(wid)
        == (parsed["project"], parsed["entity"])
        == ("p:e", "x")
    )


# Bug 5: a string where a list was expected (or a list where a string was) was read letter by letter
# or as the text of the list.
def test_a_product_owner_given_as_a_list_reaches_each_person():
    products = [
        {
            "id": "p1",
            "project": "sales",
            "owner": ["Ana@contoso.com", "bo@contoso.com"],
            "ports": [{"port": "out", "entity": "orders", "env": "prod"}],
        }
    ]
    out = impact.blast_radius(products, "sales", "orders", "prod")
    assert [p["upn"] for p in out["people"]] == [
        "ana@contoso.com",
        "bo@contoso.com",
    ] and out["unreachable"] == []


def test_followers_given_as_one_string_are_one_follower():
    products = [
        {
            "id": "p1",
            "project": "sales",
            "ports": [{"port": "out", "entity": "orders", "env": "prod"}],
        }
    ]
    out = impact.blast_radius(
        products, "sales", "orders", "prod", followers={"p1": "ana@contoso.com"}
    )
    assert (
        out["people"] == [{"upn": "ana@contoso.com", "why": ["follows p1"]}]
        and out["unreachable"] == []
    )


def test_project_contacts_given_as_one_string_are_one_contact():
    [w] = meta(
        {
            "project": {"name": "sales", "contacts": "ana@contoso.com"},
            "entities": [ENTITY],
        }
    )
    assert w["owners"]["business_contact"]["value"] == "ana@contoso.com"


def test_tags_given_as_one_string_are_one_tag():
    [w] = meta(
        {"project": {"name": "sales"}, "entities": [ENTITY]},
        assignments={"meta:sales:orders": {"tags": {"value": "gold"}}},
    )
    assert w["tags"] == ["gold"]


# Bug 6: a local pipeline run record without a run_id raised, which stopped every pipeline.
def test_a_pipeline_run_without_an_id_is_skipped():
    p = {"path": "C:/r/A.DataPipeline", "name": "A"}
    runs = [
        {"pipeline": "A", "state": "failed", "started": "1"},
        {"run_id": "r2", "pipeline": "A", "state": "succeeded", "started": "2"},
    ]
    pc = [{"id": "s1", "target": {"kind": "pipeline", "path": "C:/r/A.DataPipeline"}}]
    pc_runs = [
        {"schedule_id": "s1", "started": "0", "status": "failed"}
    ]  # a schedule row without a run id either
    [w] = inv.pipeline_workloads(
        [p], runs=runs, pc_schedules=pc, pc_runs=pc_runs, assignments={}
    )
    assert [r["id"] for r in w["runs"]] == ["r2", "s1:0"]


# Bug 7: a cached observation read "in the future" (a clock that moved) was never stale, and a read
# time given as a datetime without a zone raised.
def test_a_cached_observation_from_the_future_is_stale():
    o = model.observation(
        "s", "cached", NOW + dt.timedelta(hours=1), max_age_s=600, at=NOW
    )
    assert o["state"] == "stale" and o["age_seconds"] == -3600


def test_a_read_time_without_a_zone_is_utc():
    o = model.observation(
        "s", "cached", dt.datetime(2026, 12, 5, 11, 59), max_age_s=600, at=NOW
    )
    assert (
        o["state"] == "cached"
        and o["age_seconds"] == 60
        and o["collected_at"] == "2026-12-05T11:59:00+00:00"
    )


# Bug 8: classify_error took any message containing "login" (a name like Bloginsky) for signed out.
def test_signed_out_words_count_only_as_whole_words():
    assert (
        model.classify_error(RuntimeError("table owned by Bloginsky is missing"))[0]
        == "error"
    )
    assert (
        model.classify_error(RuntimeError("Login failed for user"))[0] == "signed_out"
    )
    assert (
        model.classify_error(RuntimeError("AADSTS50076 login_required"))[0]
        == "signed_out"
    )
    assert model.classify_error(RuntimeError("Please sign in again"))[0] == "signed_out"
