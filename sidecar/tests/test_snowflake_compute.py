"""Workspaces > Snowflake > Compute (Preview): the warehouses a connection's role sees, from one SHOW WAREHOUSES
sent as that role with no warehouse, against a fake of the SQL API. Read only, and never the token."""

from __future__ import annotations

import json
from typing import Any

from test_snowflake_objects import TOKEN, FakeSnowflake, answer
from test_snowflake_screens_rpc import Svc, submitted

from fabric_desktop.engines import snowflake_compute as sc

COLUMNS = ["name", "state", "type", "size", "min_cluster_count", "max_cluster_count", "running", "queued", "auto_suspend",
           "auto_resume", "owner", "comment", "resource_monitor", "scaling_policy"]
ROWS = [["TRANSFORM_WH", "SUSPENDED", "STANDARD", "Medium", "1", "1", "0", "0", "60", "true", "SYSADMIN", "", "null", "STANDARD"],
        ["analyst_wh", "STARTED", "STANDARD", "X-Small", "1", "1", "1", "0", "300", "true", "SYSADMIN", "", "null", "STANDARD"],
        ["LOAD_WH", "RESUMING", "STANDARD", "SMALL", "1", "3", "0", "2", "600", "true", "LOADER",
         "Nightly COPY INTO <b>from</b> the landing stage", "LOAD_MONTHLY", "STANDARD"],
        ["ML_WH", "SUSPENDED", "SNOWPARK-OPTIMIZED", "Medium", "1", "1", "0", "0", "300", "false", "ML_ADMIN", "", "", "ECONOMY"]]


def fake(rows: list[list[Any]] = ROWS) -> FakeSnowflake:
    return FakeSnowflake({"SHOW WAREHOUSES": answer(COLUMNS, rows)})


def test_one_show_warehouses_as_the_role_with_no_warehouse_lists_every_warehouse_sorted() -> None:
    f = fake()
    out = Svc(f).snowflake_warehouses("profile:team:analytics")
    assert out["ok"] and out["role"] == "ANALYST" and out["account"] == "myorg-myaccount"
    assert out["connection_warehouse"] == "DEV_WH"
    assert [w["name"] for w in out["items"]] == ["analyst_wh", "LOAD_WH", "ML_WH", "TRANSFORM_WH"]
    sent = submitted(f)
    assert [b["statement"] for b in sent] == ["SHOW WAREHOUSES"]
    assert sent[0]["role"] == "ANALYST" and not sent[0].get("warehouse"), "SHOW needs no warehouse: nothing resumes"


def test_each_warehouse_reads_as_shown_on_the_screen() -> None:
    items = {w["name"]: w for w in Svc(fake()).snowflake_warehouses("k")["items"]}
    load = items["LOAD_WH"]
    assert load == {"name": "LOAD_WH", "state": "resuming", "size": "Small", "type": "Standard", "auto_suspend": 600,
                    "auto_resume": True, "running": 0, "queued": 2, "min_clusters": 1, "max_clusters": 3,
                    "scaling_policy": "Standard", "resource_monitor": "LOAD_MONTHLY", "owner": "LOADER",
                    "comment": "Nightly COPY INTO <b>from</b> the landing stage", "credits_per_hour": 2}
    assert items["analyst_wh"]["size"] == "X-Small" and items["analyst_wh"]["credits_per_hour"] == 1
    assert items["TRANSFORM_WH"]["resource_monitor"] == "", "Snowflake's null is no monitor"
    ml = items["ML_WH"]
    assert ml["type"] == "Snowpark-optimized" and ml["credits_per_hour"] is None, "no rate is made up for other types"
    assert ml["auto_resume"] is False and ml["scaling_policy"] == "Economy"


def test_sizes_are_read_however_snowflake_spells_them() -> None:
    for raw, size, rate in [("XSMALL", "X-Small", 1), ("X-Large", "X-Large", 16), ("XXLARGE", "2X-Large", 32),
                            ("3X-Large", "3X-Large", 64), ("6XLARGE", "6X-Large", 512), ("Odd", "Odd", None)]:
        w = sc._warehouse({"name": "W", "type": "STANDARD", "size": raw})
        assert (w["size"], w["credits_per_hour"]) == (size, rate), raw


def test_a_role_that_sees_none_gets_an_empty_list() -> None:
    out = Svc(fake([])).snowflake_warehouses("k")
    assert out["ok"] and out["items"] == [] and not out["more"]


def test_a_refused_token_is_an_answer_without_the_token() -> None:
    out = Svc(FakeSnowflake(status=401)).snowflake_warehouses("k")
    assert not out["ok"] and out["items"] == [] and TOKEN not in json.dumps(out)


def test_only_a_snowflake_connection() -> None:
    svc = Svc(fake(), conn={"platform": "databricks", "id": "x"})
    try:
        svc.snowflake_warehouses("k")
    except ValueError as exc:
        assert "isn't a Snowflake connection" in str(exc)
    else:
        raise AssertionError("a Databricks connection was read as Snowflake")



def test_it_is_a_read_that_writes_no_audit_line() -> None:
    from fabric_desktop import audit
    assert "snowflake_warehouses" in audit.READ_ONLY
