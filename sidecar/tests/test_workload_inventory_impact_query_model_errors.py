"""Inventory (workloads/inventory.py), impact (workloads/impact.py), the list (workloads/query.py) and
the model (workloads/model.py) on input the other tests don't send: fields left out or of the wrong
type, times that can't be read, have no zone or sit at the ends of the calendar, empty collections,
odd numbers, and errors raised by whatever was being read. Run logs, schedules and catalogs are
written by other tools and other machines, so these pin down what each function does with them."""

import datetime as dt
import time

import pytest

from fabric_desktop.errors import NotSetUp
from fabric_desktop.workloads import inventory as inv
from fabric_desktop.workloads import model, query
from fabric_desktop.workloads.impact import blast_radius, workload_entity
from fabric_desktop.workloads.model import HEALTH, HEALTH_LABELS

UTC = dt.timezone.utc
AT = dt.datetime(2027, 1, 15, 8, 0, tzinfo=UTC)
START = "2027-01-15T08:00:00Z"


@pytest.fixture
def away_from_utc():
    """Run in a zone that isn't UTC, so reading a time with no zone as local time would show.

    Windows has no time.tzset, so there the test runs in the machine's own zone instead.
    """
    if not hasattr(time, "tzset"):
        yield
        return
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("TZ", "Asia/Kolkata")
        time.tzset()
        yield
    time.tzset()  # back to the process's own TZ, set or not


# ---- model: times


@pytest.mark.parametrize(
    "value",
    [None, "", 0, "not a time", "2027-13-01T00:00:00Z", ["2027-01-15"], {"at": START}],
    ids=["none", "empty", "zero", "unreadable", "month 13", "a list", "a dict"],
)
def test_a_time_that_is_missing_or_cant_be_read_is_none(value):
    assert model.parse_time(value) is None


def test_a_date_with_no_time_is_midnight_utc():
    assert model.parse_time("2027-01-15") == dt.datetime(2027, 1, 15, tzinfo=UTC)


def test_the_first_and_last_moments_of_the_calendar_are_read_as_utc(away_from_utc):
    first = model.parse_time("0001-01-01T00:00:00")
    last = model.parse_time("9999-12-31T23:59:59Z")
    assert first == dt.datetime(1, 1, 1, tzinfo=UTC)
    assert last == dt.datetime(9999, 12, 31, 23, 59, 59, tzinfo=UTC)
    assert model.iso(first) == "0001-01-01T00:00:00+00:00"
    assert model.iso(last) == "9999-12-31T23:59:59+00:00"


def test_true_as_a_time_is_one_second_after_the_epoch():
    assert model.parse_time(True) == dt.datetime(1970, 1, 1, 0, 0, 1, tzinfo=UTC)


def test_no_time_has_no_iso_text():
    assert model.iso(None) is None


# ---- model: observations


def test_a_cached_read_whose_time_cant_be_read_is_stale_only_when_it_has_a_max_age():
    with_age = model.observation("s", "cached", "not a time", max_age_s=60, at=AT)
    without = model.observation("s", "cached", "not a time", at=AT)
    assert (with_age["state"], with_age["collected_at"], with_age["age_seconds"]) == (
        "stale",
        None,
        None,
    )
    assert without["state"] == "cached" and without["age_seconds"] is None


def test_a_cached_read_from_year_one_is_stale_and_says_how_old_it_is():
    obs = model.observation("s", "cached", "0001-01-01T00:00:00Z", max_age_s=60, at=AT)
    assert (
        obs["state"] == "stale" and obs["collected_at"] == "0001-01-01T00:00:00+00:00"
    )
    assert obs["age_seconds"] == round(
        (AT - dt.datetime(1, 1, 1, tzinfo=UTC)).total_seconds()
    )


def test_a_negative_max_age_makes_even_a_fresh_cached_read_stale():
    assert model.observation("s", "cached", AT, max_age_s=-1, at=AT)["state"] == "stale"


def test_a_max_age_only_turns_cached_reads_stale_never_live_ones():
    old = "2000-01-01T00:00:00Z"
    assert model.observation("s", "live", old, max_age_s=0, at=AT)["state"] == "live"
    assert model.observation("s", "error", old, max_age_s=0, at=AT)["state"] == "error"


def test_a_read_time_given_as_seconds_since_the_epoch_is_read():
    obs = model.observation(
        "s", "live", 60, at=dt.datetime(1970, 1, 1, 0, 2, tzinfo=UTC)
    )
    assert (
        obs["collected_at"] == "1970-01-01T00:01:00+00:00" and obs["age_seconds"] == 60
    )


@pytest.mark.parametrize("state", [None, "", "LIVE", 3])
def test_an_observation_state_that_isnt_one_of_the_known_ones_is_refused(state):
    with pytest.raises(ValueError, match="unknown observation state"):
        model.observation("s", state)


# ---- model: run states and ids


@pytest.mark.parametrize("status", [None, "", 3, True, "Weird"])
def test_a_run_status_that_is_missing_or_unknown_is_unknown(status):
    assert model.run_state(status) == "unknown"
    assert model.run_state(status, "fabric") == "unknown"


def test_a_fabric_status_is_case_sensitive_but_local_names_are_read_in_any_case():
    assert model.run_state("completed", "fabric") == "unknown"
    assert model.run_state("Completed", "local") == "unknown"
    assert model.run_state("SUCCEEDED") == "ok"
    assert model.run_state("Ok", "fabric") == "ok"


@pytest.mark.parametrize("wid", [None, "", 5, "meta", "fabric:", "nothing:at:all"])
def test_something_that_isnt_a_workload_id_is_refused(wid):
    with pytest.raises(ValueError, match="isn't a workload id"):
        model.parse_id(wid)


def test_a_fabric_item_id_keeps_any_colons_after_its_workspace():
    assert model.parse_id("fabric:w:i:j") == {
        "kind": "fabric_item",
        "workspace_id": "w",
        "item_id": "i:j",
    }


# ---- model: read errors


class Status(Exception):
    def __init__(self, status, text="the service said no"):
        super().__init__(text)
        self.status = status


@pytest.mark.parametrize("status", ["401", None, True, 401.0])
def test_a_status_that_isnt_a_whole_number_is_ignored(status):
    assert model.classify_error(Status(status)) == (
        "error",
        "Status: the service said no",
    )


def test_a_status_code_attribute_or_a_response_carries_the_status_too():
    class Coded(Exception):
        status_code = 403

    class Response:
        status_code = 429

    class WithResponse(Exception):
        response = Response()

    assert model.classify_error(Coded())[0] == "unauthorized"
    assert model.classify_error(WithResponse())[0] == "throttled"


def test_a_status_wins_over_words_that_say_something_else():
    assert model.classify_error(Status(429, "please sign in"))[0] == "throttled"


def test_not_set_up_wins_over_any_status_or_words():
    exc = NotSetUp("sign in and assign a workspace (403)")
    exc.status = 503
    assert model.classify_error(exc) == (
        "not_set_up",
        "sign in and assign a workspace (403)",
    )


@pytest.mark.parametrize(
    ("exc", "state"),
    [
        (PermissionError(), "unauthorized"),
        (TimeoutError(), "offline"),
        (ConnectionResetError(), "offline"),
        (RuntimeError("HTTP 403 from the service"), "unauthorized"),
        (RuntimeError("InsufficientScopes"), "unauthorized"),
        (RuntimeError("Too Many Requests"), "throttled"),
        (RuntimeError("interaction_required"), "signed_out"),
        (RuntimeError("name resolution failed"), "offline"),
    ],
    ids=[
        "permission",
        "timeout",
        "connection reset",
        "403 in words",
        "scopes",
        "too many",
        "interaction",
        "dns",
    ],
)
def test_an_error_with_no_status_is_judged_by_its_type_then_its_words(exc, state):
    assert model.classify_error(exc)[0] == state


@pytest.mark.parametrize(
    ("exc", "text"),
    [
        (Exception(), "Exception: "),
        (KeyError("x"), "KeyError: 'x'"),
        (OSError(22, "Invalid argument"), "OSError: [Errno 22] Invalid argument"),
    ],
    ids=["no message", "key error", "errno 22"],
)
def test_an_error_nothing_recognises_is_shown_as_its_type_and_message(exc, text):
    assert model.classify_error(exc) == ("error", text)


# ---- inventory: metadata runs


def run(**kw):
    return inv.meta_run(kw, "prod", "s")


@pytest.mark.parametrize("started", [None, "", "not a time", ["x"], {"a": 1}])
def test_a_run_whose_start_cant_be_read_has_no_start_or_end(started):
    r = run(started_at=started, seconds=30)
    assert r["started_at"] is None and r["ended_at"] is None and r["seconds"] == 30


def test_a_run_started_with_no_zone_is_read_as_utc_whatever_the_pcs_zone(away_from_utc):
    r = run(started_at="2027-01-15T08:00:00", seconds=60)
    assert (
        r["started_at"] == "2027-01-15T08:00:00+00:00"
        and r["ended_at"] == "2027-01-15T08:01:00+00:00"
    )


def test_a_run_started_with_an_offset_is_shown_in_utc():
    assert (
        run(started_at="2027-01-15T10:00:00+02:00")["started_at"]
        == "2027-01-15T08:00:00+00:00"
    )


def test_a_run_at_the_ends_of_the_calendar_keeps_its_times_when_they_fit():
    assert (
        run(started_at="0001-01-01T00:00:00", seconds=1)["ended_at"]
        == "0001-01-01T00:00:01+00:00"
    )
    assert (
        run(started_at="9999-12-31T23:59:58Z", seconds=1)["ended_at"]
        == "9999-12-31T23:59:59+00:00"
    )


def test_seconds_as_text_or_true_or_a_negative_number_are_added_as_given():
    assert (
        run(started_at=START, seconds="90")["ended_at"] == "2027-01-15T08:01:30+00:00"
    )
    assert (
        run(started_at=START, seconds=True)["ended_at"] == "2027-01-15T08:00:01+00:00"
    )
    assert run(started_at=START, seconds=-60)["ended_at"] == "2027-01-15T07:59:00+00:00"
    assert run(started_at=START, seconds=0.5)["ended_at"] == "2027-01-15T08:00:00+00:00"


@pytest.mark.parametrize(
    ("fields", "where"),
    [
        ({"batch_id": 5}, "this_pc"),
        ({"worker": 0}, "this_pc"),
        ({"worker": ""}, "this_pc"),
        ({"compute": "FABRIC"}, "this_pc"),
    ],
    ids=["a numeric batch", "worker zero", "empty worker", "fabric in capitals"],
)
def test_a_run_without_a_plain_fabric_batch_or_a_worker_ran_on_this_pc(fields, where):
    assert run(**fields)["where"] == where


def test_a_run_with_no_fields_at_all_is_an_unknown_run_on_this_pc():
    r = run()
    assert (
        r["id"],
        r["state"],
        r["native_status"],
        r["where"],
        r["ran_on"],
        r["message"],
        r["rows"],
    ) == (
        "",
        "unknown",
        None,
        "this_pc",
        "This PC",
        "",
        None,
    )
    assert r["open"] == {"kind": "meta_run", "run_id": None, "env": "prod"}


# ---- inventory: Fabric jobs, schedule runs and pipeline runs


@pytest.mark.parametrize(
    ("reason", "message"),
    [
        ("boom", "boom"),
        (["boom"], "['boom']"),
        ({}, "fallback"),
        ({"message": None}, "fallback"),
        (None, "fallback"),
    ],
    ids=["text", "a list", "an empty dict", "a dict without a message", "none"],
)
def test_a_fabric_jobs_failure_reason_of_any_shape_becomes_text_or_falls_back(
    reason, message
):
    assert (
        inv.fabric_job({"failureReason": reason, "message": "fallback"})["message"]
        == message
    )


def test_a_fabric_job_with_no_reason_and_a_missing_message_has_no_message():
    assert inv.fabric_job({"message": None})["message"] is None
    assert inv.fabric_job({})["message"] == ""


def test_a_schedule_run_with_no_fields_is_unknown_and_named_by_two_nones():
    r = inv.pc_schedule_run({})
    assert (r["id"], r["state"], r["message"], r["open"]) == (
        "None:None",
        "unknown",
        "",
        {"kind": "pc_schedule", "schedule_id": None},
    )


@pytest.mark.parametrize(
    ("options", "mocked"),
    [
        (None, 0),
        ({}, 0),
        ({"mocked": None}, 0),
        ({"mocked": []}, 0),
        ({"mocked": ["a", "b"]}, 2),
    ],
    ids=["none", "empty", "mocked none", "mocked empty", "two mocked"],
)
def test_a_pipeline_run_counts_only_the_activities_it_lists_as_mocked(options, mocked):
    assert inv.pipeline_run({"options": options})["mocked"] == mocked


def test_a_pipeline_run_with_no_fields_is_unknown_and_has_no_message():
    r = inv.pipeline_run({})
    assert (r["id"], r["state"], r["message"], r["mocked"]) == ("", "unknown", "", 0)


def test_an_interrupted_pipeline_run_keeps_the_message_it_was_given():
    r = inv.pipeline_run({"state": "interrupted"}, "Stopped by hand")
    assert r["state"] == "cancelled" and r["message"] == "Stopped by hand"


# ---- inventory: owners


@pytest.mark.parametrize("value", ["", "   ", None], ids=["empty", "spaces", "none"])
def test_a_blank_declared_owner_gives_way_to_one_assigned_here(value):
    declared = {"team": (value, "project.toml")} if value is not None else {}
    out = inv.owners(declared, {"team": {"value": "Sales"}})
    assert out["team"]["source"] == "assigned" and out["team"]["value"] == "Sales"


def test_a_declared_owner_given_as_a_number_is_shown_as_text():
    assert inv.owners({"team": (42, "x")}, {})["team"]["value"] == "42"


@pytest.mark.parametrize("value", ["TBD", " me ", "Someone", "unknown"])
def test_a_template_placeholder_owner_in_any_case_or_spacing_is_a_placeholder(value):
    out = inv.owners({"team": (value, "x")}, {})["team"]
    assert out["placeholder"] is True and out["value"] == value.strip()


def test_roles_that_arent_known_are_left_out():
    assert inv.owners({"boss": ("ana", "x")}, {"sponsor": {"value": "bo"}}) == {}


# ---- inventory: metadata workloads


def meta(project, env_data=None, **kw):
    args = {
        "version": "v2",
        "impacts": {},
        "env_data": env_data or {},
        "freshness": [],
        "pc_schedules": [],
        "fabric_schedules": {},
        "assignments": {},
    } | kw
    return inv.meta_workloads(project, **args)


ENTITY = {"name": "orders"}


@pytest.mark.parametrize(
    "project",
    [{}, {"entities": None}, {"entities": []}],
    ids=["empty", "none", "no entities"],
)
def test_a_project_with_no_entities_has_no_workloads(project):
    assert meta(project) == []


def test_a_project_whose_identity_is_none_gets_the_default_name():
    [w] = meta({"project": None, "entities": [ENTITY]})
    assert w["id"] == "meta:project:orders"


@pytest.mark.parametrize(
    "env_data",
    [{}, {"qa": {"configured": True}}, {"prod": {}}, {"prod": {"configured": False}}],
    ids=["none", "an unknown environment", "no flag", "not configured"],
)
def test_an_entity_has_no_deployment_where_no_known_environment_is_configured(env_data):
    [w] = meta({"entities": [ENTITY]}, env_data)
    assert w["deployments"] == [] and w["runs"] == []


def test_an_environment_with_no_runs_or_no_observation_is_not_collected_yet_and_offers_a_run():
    [w] = meta(
        {"entities": [ENTITY]},
        {"prod": {"configured": True, "runs": None, "observation": None}},
    )
    [d] = w["deployments"]
    assert (
        d["latest_run"] is None
        and d["observation"]["state"] == "unknown"
        and d["actions"] == ["run"]
    )


def test_runs_without_an_entity_belong_to_no_entity():
    [w] = meta(
        {"entities": [ENTITY]},
        {"prod": {"configured": True, "runs": [{"status": "ok"}]}},
    )
    assert w["runs"] == []


def test_runs_whose_start_cant_be_read_are_kept_and_sorted_last():
    runs = [
        {"entity": "orders", "run_id": "a", "started_at": "junk"},
        {"entity": "orders", "run_id": "b", "started_at": START},
    ]
    [w] = meta({"entities": [ENTITY]}, {"prod": {"configured": True, "runs": runs}})
    assert [r["id"] for r in w["runs"]] == ["b", "a"]


def test_missing_reads_ports_and_impacts_are_empty_dependencies():
    project = {
        "entities": [ENTITY | {"reads": None}],
        "products": [{"name": "p", "ports": None}],
    }
    [w] = meta(project)
    assert w["dependencies"] == {"upstream": [], "downstream": [], "products": []}


def test_an_entity_with_no_layer_or_description_still_has_search_text():
    [w] = meta({"entities": [ENTITY | {"layer": None, "description": None}]})
    assert w["search"] == "orders project    " and w["description"] == ""


def test_an_assignment_with_no_tags_or_criticality_has_none():
    for assigned in ({}, {"tags": None}, {"tags": {"value": None}}, {"tags": {}}):
        [w] = meta(
            {"entities": [ENTITY]}, assignments={"meta:project:orders": assigned}
        )
        assert w["tags"] == [] and w["criticality"] is None


def test_a_schedule_for_all_entities_is_one_with_no_list_or_an_empty_one():
    pc = [
        {"id": "none", "target": {"kind": "meta", "env": "prod", "entities": None}},
        {"id": "empty", "target": {"kind": "meta", "env": "prod", "entities": []}},
        {"id": "no target", "target": None},
    ]
    [w] = meta({"entities": [ENTITY]}, {"prod": {"configured": True}}, pc_schedules=pc)
    assert [s["id"] for s in w["deployments"][0]["schedules"]] == ["none", "empty"]


# ---- inventory: notebooks


def notebooks(nbs, **kw):
    args = {
        "links": {},
        "fabric_runs": [],
        "fabric_items": None,
        "fabric_items_obs": model.observation("Fabric items", "live", at=AT),
        "fabric_schedules": [],
        "pc_schedules": [],
        "pc_runs": [],
        "assignments": {},
    } | kw
    return inv.notebook_workloads(nbs, **args)


def test_no_notebooks_have_no_workloads():
    assert notebooks([]) == []


def test_a_notebook_with_no_lakehouse_or_workspace_says_so():
    [w] = notebooks([{"name": "Load", "lakehouse": None, "workspace": None}])
    assert (
        w["deployments"][0]["tables_in"] == "No lakehouse attached"
        and w["link"] is None
    )
    assert w["search"] == "Load  "


def test_schedules_without_a_target_belong_to_no_notebook():
    [w] = notebooks(
        [{"name": "Load"}], pc_schedules=[{"id": "s", "target": None}, {"id": "t"}]
    )
    assert (
        w["deployments"][0]["schedules"] == [] and w["deployments"][0]["actions"] == []
    )


@pytest.mark.parametrize("items", [None, []], ids=["not read", "none found"])
def test_a_notebook_with_a_publish_workspace_but_no_items_read_isnt_linked(items):
    [w] = notebooks(
        [{"name": "Load", "workspace": {"workspace_id": "w"}}], fabric_items=items
    )
    assert w["link"] is None and len(w["deployments"]) == 1


def test_two_fabric_notebooks_with_the_same_name_link_neither():
    same = {"workspace_id": "w", "type": "Notebook", "displayName": "Load"}
    [w] = notebooks(
        [{"name": "Load", "workspace": {"workspace_id": "w"}}],
        fabric_items=[same | {"id": "a"}, same | {"id": "b"}],
    )
    assert w["link"] is None


def test_a_run_without_an_item_id_doesnt_link_a_notebook():
    [w] = notebooks(
        [{"name": "Load"}],
        fabric_runs=[{"kind": "Notebook run", "name": "Load", "item_id": ""}],
    )
    assert w["link"] is None


def test_a_schedules_empty_last_run_adds_no_run():
    [w] = notebooks(
        [{"name": "Load"}],
        links={"Load": {"workspace_id": "w", "item_id": "i"}},
        fabric_schedules=[{"item_id": "i", "last": {}}, {"item_id": "i", "last": None}],
    )
    assert w["runs"] == [] and w["deployments"][1]["latest_run"] is None


# ---- inventory: pipelines


def pipelines(pls, **kw):
    args = {"runs": [], "pc_schedules": [], "pc_runs": [], "assignments": {}} | kw
    return inv.pipeline_workloads(pls, **args)


def test_no_pipelines_and_no_schedules_have_no_workloads():
    assert pipelines([]) == []


@pytest.mark.parametrize(
    "target",
    [
        None,
        {},
        {"kind": "pipeline"},
        {"kind": "pipeline", "path": ""},
        {"kind": "notebook", "path": "x"},
    ],
    ids=["no target", "empty target", "no path", "empty path", "another kind"],
)
def test_a_schedule_without_a_pipeline_path_adds_no_pipeline(target):
    assert pipelines([], pc_schedules=[{"id": "s", "target": target}]) == []


def test_a_pipeline_whose_path_is_a_number_is_listed_by_it_as_text():
    [w] = pipelines([{"path": 5, "name": "A"}])
    assert w["id"] == "pipeline:5" and w["definition"]["path"] == "5"


def test_a_pipeline_with_an_empty_problem_has_no_errors():
    [w] = pipelines([{"path": "p", "name": "A", "problem": ""}])
    assert w["errors"] == [] and w["description"] == ""


def test_a_schedule_row_whose_run_record_is_gone_is_shown_from_the_row():
    pc = [{"id": "s", "target": {"kind": "pipeline", "path": "p"}}]
    rows = [{"schedule_id": "s", "run_id": "gone", "started": "t", "status": "blocked"}]
    [w] = pipelines([{"path": "p", "name": "A"}], pc_schedules=pc, pc_runs=rows)
    assert [(r["id"], r["state"], r["source"]) for r in w["runs"]] == [
        ("s:t", "failed", "Schedules on this PC")
    ]


# ---- inventory: Fabric items


def fabric(items, **kw):
    args = {
        "items_obs": model.observation("Fabric items", "live", at=AT),
        "linked": set(),
        "fabric_schedules": [],
        "fabric_runs": [],
        "assignments": {},
    } | kw
    return inv.fabric_workloads(items, **args)


def test_fabric_items_of_no_type_or_an_unsupported_type_are_left_out():
    items = [
        {"id": "a", "workspace_id": "w"},
        {"type": "Report", "id": "b", "workspace_id": "w"},
        {"type": None},
    ]
    assert fabric(items) == []


def test_linked_items_are_left_out_whatever_collection_names_them():
    item = {"type": "Notebook", "id": "i", "workspace_id": "w"}
    assert (
        fabric([item], linked=["i"]) == [] and fabric([item], linked={"i": True}) == []
    )


def test_a_fabric_item_with_an_empty_name_is_named_by_its_id_and_not_observed():
    [w] = fabric(
        [{"type": "DataPipeline", "id": "i", "workspace_id": "w", "displayName": None}]
    )
    assert w["name"] == "i" and w["group"]["label"] == "w"
    assert w["deployments"][0]["observation"]["state"] == "unknown"


def test_a_fabric_schedule_with_an_empty_last_run_adds_no_run():
    [w] = fabric(
        [{"type": "Notebook", "id": "i", "workspace_id": "w"}],
        fabric_schedules=[{"item_id": "i", "last": {}}, {"item_id": "i"}],
    )
    assert w["runs"] == [] and len(w["deployments"][0]["schedules"]) == 2


# ---- impact


@pytest.mark.parametrize(
    "workload",
    [
        None,
        "",
        0,
        5,
        "meta:",
        "meta:p",
        "meta::e",
        "meta:p:",
        "META:p:e",
        " meta:p:e",
        "notebook:p:e",
        ["meta", "p", "e"],
    ],
)
def test_something_that_isnt_a_metadata_workload_has_no_entity(workload):
    assert workload_entity(workload) is None


P = {
    "id": "p1",
    "project": "sales",
    "ports": [{"port": "o", "entity": "orders", "env": "prod"}],
}


def radius(products, **kw):
    return blast_radius(products, "sales", "orders", "prod", **kw)


def test_no_products_reach_nobody():
    assert radius([]) == {
        "project": "sales",
        "entity": "orders",
        "env": "prod",
        "products": [],
        "consumers": [],
        "people": [],
        "unreachable": [],
    }


@pytest.mark.parametrize(
    "product",
    [
        P | {"ports": None},
        P | {"ports": []},
        P | {"status": "draft"},
        P | {"project": None},
    ],
    ids=["ports none", "no ports", "a draft", "no project"],
)
def test_a_product_with_no_matching_port_or_still_a_draft_isnt_hit(product):
    assert radius([product])["products"] == []


def test_a_product_with_no_consumers_or_owner_is_hit_but_reaches_nobody():
    out = radius([P | {"consumers": None, "owner": None}])
    assert (
        [p["id"] for p in out["products"]] == ["p1"]
        and out["people"] == []
        and out["unreachable"] == []
    )


def test_a_project_reading_its_own_product_isnt_a_consumer():
    assert (
        radius([P | {"consumers": [{"port": "o", "consumer_project": "sales"}]}])[
            "consumers"
        ]
        == []
    )


def test_a_consumer_linked_by_nobody_names_no_one():
    out = radius(
        [
            P
            | {
                "consumers": [
                    {"port": "o", "consumer_project": "mk", "updated_by": None}
                ]
            }
        ]
    )
    assert (
        out["consumers"][0]["linked_by"] == ""
        and out["people"] == []
        and out["unreachable"] == []
    )


def test_owners_split_on_commas_and_semicolons_and_blank_names_drop_out():
    out = radius([P | {"owner": " A@X.com; b@x.com,, ;"}])
    assert [p["upn"] for p in out["people"]] == ["a@x.com", "b@x.com"]


def test_an_owner_given_as_a_number_cant_be_sent_a_notice():
    out = radius([P | {"owner": 5}])
    assert out["people"] == [] and out["unreachable"] == ["5"]


def test_followers_that_are_missing_or_not_names_are_unreachable_or_ignored():
    assert radius([P], followers=None)["people"] == []
    assert radius([P], followers={"p1": None})["people"] == []
    out = radius([P], followers={"p1": [None, 5, "C@X.COM"]})
    assert [p["upn"] for p in out["people"]] == ["c@x.com"] and out["unreachable"] == [
        "5",
        "none",
    ]


def test_whoever_is_asking_is_left_out_in_any_case_and_nobody_asking_leaves_everyone_in():
    assert radius([P | {"owner": "a@x.com"}], me="A@X.COM")["people"] == []
    assert [
        p["upn"] for p in radius([P | {"owner": "a@x.com"}], me=None)["people"]
    ] == ["a@x.com"]


def test_a_product_with_an_empty_name_is_named_by_its_id():
    assert radius([P | {"name": ""}])["products"][0]["name"] == "p1"


# ---- query


def wl(name, health="healthy", deployments=None, **extra):
    return {
        "id": name,
        "name": name,
        "kind": "notebook",
        "kind_label": "Notebook",
        "group": {"id": "p", "label": "p"},
        "health": health,
        "health_label": HEALTH_LABELS[health],
        "health_rank": HEALTH.index(health),
        "readiness": {"state": "ready"},
        "unowned": True,
        "partial": False,
        "capabilities": [],
        "findings": [],
        "owners": {},
        "deployments": [{"location": {"kind": "this_pc", "label": "This PC"}}]
        if deployments is None
        else deployments,
        **extra,
    }


def test_an_empty_list_has_no_rows_or_groups_and_every_view_counts_zero():
    page = query.select([])
    assert (page["total"], page["groups"], page["rows"]) == (0, [], [])
    assert {v["count"] for v in page["views"]} == {0}


@pytest.mark.parametrize(
    ("limit", "kept"),
    [("5", 5), (True, 1), (2.9, 2), (-3, 1), (False, 1)],
    ids=["text", "true", "a fraction", "negative", "false"],
)
def test_a_page_size_of_an_odd_type_is_read_as_a_whole_number_within_bounds(
    limit, kept
):
    assert query.select([wl("a")], limit=limit)["limit"] == kept


@pytest.mark.parametrize("limit", ["abc", None])
def test_a_page_size_that_isnt_a_number_is_refused(limit):
    with pytest.raises((ValueError, TypeError)):
        query.select([wl("a")], limit=limit)


def test_an_offset_past_the_end_has_no_rows_but_keeps_the_total():
    page = query.select([wl("a")], offset=10**9)
    assert page["total"] == 1 and page["rows"] == [] and page["offset"] == 10**9


def test_an_offset_of_true_skips_one_row():
    assert [
        r["name"]
        for r in query.select([wl("a"), wl("b")], group="none", offset=True)["rows"]
    ] == ["b"]


def test_a_search_of_only_spaces_matches_everything():
    assert query.select([wl("a")], query="   \t ")["total"] == 1


@pytest.mark.parametrize(
    ("arg", "match"), [("view", "view is one of"), ("group", "group is one of")]
)
def test_no_view_or_group_is_refused(arg, match):
    with pytest.raises(ValueError, match=match):
        query.select([wl("a")], **{arg: None})


def test_owners_that_are_missing_make_nothing_mine_and_group_under_no_owner():
    page = query.select([wl("a", owners=None)], view="mine", user="a@x.com")
    assert page["total"] == 0
    assert [
        g["label"]
        for g in query.select([wl("a", owners=None)], group="owner")["groups"]
    ] == ["No owner"]


def test_nobody_signed_in_owns_nothing_even_with_no_user_at_all():
    assert query.is_mine({"owners": {"team": {"value": "a@x.com"}}}, None) is False


def test_an_owner_given_as_a_number_is_mine_when_my_name_is_that_number():
    assert query.is_mine({"owners": {"team": {"value": 5}}}, "5@contoso.com") is True


def test_a_placeholder_team_falls_through_to_the_technical_owner():
    w = wl(
        "a",
        owners={
            "team": {"value": "me", "placeholder": True},
            "technical_owner": {"value": "Dana"},
        },
    )
    [g] = query.select([w], group="owner")["groups"]
    assert (g["id"], g["label"]) == ("owner:dana", "Dana")


def test_a_workload_with_no_deployments_is_on_this_pc_for_grouping_and_in_no_place_for_views():
    page = query.select([wl("a", deployments=[])], group="environment")
    assert [(g["id"], g["label"]) for g in page["groups"]] == [("env:pc", "This PC")]
    counts = {v["id"]: v["count"] for v in page["views"]}
    assert (
        counts["this_pc"] == 0 and counts["fabric"] == 0 and counts["production"] == 0
    )


def test_a_missing_criticality_tags_or_environment_label_doesnt_stop_a_search():
    deps = [
        {
            "env": None,
            "env_label": None,
            "location": {"kind": "this_pc", "label": "This PC"},
        }
    ]
    w = wl("a", deployments=deps, criticality=None, tags=None)
    assert query.select([w], query="pc")["total"] == 1


def test_a_row_with_no_runs_anywhere_has_no_last_run_and_no_headline():
    deps = [{"location": {"kind": "this_pc", "label": "x"}, "latest_run": None}]
    r = query.row(
        wl("a", deployments=deps, findings=[{"level": "notice", "title": "n"}])
    )
    assert (
        r["last_run"] is None
        and r["headline"] is None
        and r["deployments"][0]["actions"] == []
    )


def test_a_row_with_a_run_with_no_start_time_still_shows_it_as_the_last_run():
    deps = [
        {
            "location": {"kind": "this_pc", "label": "x"},
            "latest_run": {"state": "failed"},
        }
    ]
    assert query.row(wl("a", deployments=deps))["last_run"] == {"state": "failed"}
