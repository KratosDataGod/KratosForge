"""Kill tests for connection_check.py (mutation testing batch 637).

Each test pins a code, a plural, a fallback or a limit the module's other tests left open. The adapters are
fed the dicts their checks return, so nothing is sent anywhere."""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest

from fabric_desktop import connection_check as cc
from fabric_desktop.fabric_api import FabricError


def test_a_problem_and_a_result_are_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        cc.Problem("f", "r", "x.").fix = "y."  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        cc.ConnectionCheck("fabric", True).signed_in = False  # type: ignore[misc]


def test_a_line_keeps_600_characters():
    assert len(cc._line("x" * 700)) == 600


# --- Snowflake

def test_snowflake_codes_come_from_the_message_or_are_empty():
    out = cc.from_snowflake({"signed_in": False, "problems": [
        {"field": "sign-in", "message": "Refused (HTTP 401)"},
        {"field": "sign-in", "message": "Refused (HTTP 401, code 390114)"},
        {"message": "No code here"}]}, {})
    assert [p.code for p in out.problems] == ["HTTP 401", "390114", ""]


def test_snowflake_signed_out_has_no_default_role_scope():
    out = cc.from_snowflake({"signed_in": False, "identity": {"default_role": "PUBLIC"}}, {"role": ""})
    assert out.scope == ""
    out = cc.from_snowflake({"signed_in": True, "identity": {"default_role": "PUBLIC"}}, {"role": ""})
    assert out.scope == "default role PUBLIC"


def test_snowflake_native_fields_not_given_are_empty():
    native = cc.from_snowflake({"signed_in": True}, {}).native
    assert (native["database"], native["schema"], native["warehouse"]) == ("", "", "")


# --- Databricks

def dbx(warehouses: list[Any], clusters: list[Any], catalogs: list[Any], metastore: dict[str, Any]) -> cc.ConnectionCheck:
    return cc.from_databricks({"host": "https://h", "signed_in": True, "parts": {
        "identity": {"ok": True, "value": {"user": "me"}}, "warehouses": {"ok": True, "value": warehouses},
        "clusters": {"ok": True, "value": clusters}, "metastore": {"ok": True, "value": metastore},
        "catalogs": {"ok": True, "value": catalogs}}})


def test_databricks_says_one_warehouse_cluster_and_catalog_in_the_singular():
    out = dbx([{}], [{"connect": {"usable": True}}], [{}], {"name": "ms", "id": "x"})
    assert out.can == ("See 1 SQL warehouse.", "See 1 cluster, 1 of which Databricks Connect can use.",
                       "Read Unity Catalog metastore ms.", "See 1 catalog.")


def test_databricks_names_a_metastore_by_its_id_only_without_a_name():
    assert dbx([], [], [], {"id": "x"}).can[2] == "Read Unity Catalog metastore x."


# --- Fabric

def test_fabric_says_one_workspace_in_the_singular_and_none_without_the_count():
    rows = [{"key": "sign_in", "status": "ok", "text": "x"},
            {"key": "fabric", "status": "ok", "text": "You can see 1 workspace."}]
    out = cc.from_fabric(rows, "u", "t")
    assert out.scope == "1 Fabric workspace" and out.native["workspaces"] == 1
    out = cc.from_fabric([{"key": "fabric", "status": "ok", "text": "Fabric answers."}], "u", "t")
    assert out.scope == "" and out.native["workspaces"] == 0


def test_fabric_signed_out_has_no_scope_even_with_a_count():
    out = cc.from_fabric([{"key": "fabric", "status": "ok", "text": "You can see 3 workspaces."}], None, "t")
    assert out.scope == "" and out.native["workspaces"] == 3


def test_fabric_refusing_with_another_status_is_a_fabric_problem_to_retry():
    problem = cc._fabric_failure(FabricError("Fabric is busy.", code="Busy", status=500))
    assert problem == cc.Problem("fabric", "Fabric is busy.", cc.FABRIC_RETRY_FIX, "HTTP 500 Busy")


def test_capacities_not_asked_for_are_refused():
    with pytest.raises(PermissionError, match="Capacities weren't asked for."):
        cc._no_capacities()
