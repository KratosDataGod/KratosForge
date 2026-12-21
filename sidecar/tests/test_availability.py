"""Availability from the registry (PAR-005, availability.py): can this action run here, and on what."""

import copy

import pytest

from fabric_desktop import capability_registry as cr
from fabric_desktop import connprofiles
from fabric_desktop.availability import CLOUD, SIMULATED_LABEL, availability
from fabric_desktop.engines import registry

FABRIC = {"platform": "fabric", "workspace": {"id": "ws-1", "name": "Sales"}, "lakehouse_id": "lh-1"}
DATABRICKS = {"platform": "databricks", "host": "https://adb-1.azuredatabricks.net",
              "compute": {"warehouse_id": "wh-1", "cluster_id": "0101-abc", "serverless": False}}
SNOWFLAKE = {"platform": "snowflake", "account": "org-acct", "warehouse": "DEV_WH"}
CONNECTIONS = {"fabric": FABRIC, "databricks": DATABRICKS, "snowflake": SNOWFLAKE}


def _all_answers():
    for cap in cr.CAPABILITIES:
        yield availability(cap.id, None, "local")
        for runtime in CLOUD:
            for conn in (None, FABRIC, DATABRICKS, SNOWFLAKE, {"platform": runtime}):
                yield availability(cap.id, conn, runtime)


# ---- each platform, cloud and local capabilities

@pytest.mark.parametrize("cap, engine", [("sql.spark", "fabric-spark"), ("python", "fabric-spark"),
                                         ("pyspark", "fabric-spark"), ("scala", "fabric-spark")])
def test_fabric_runs_its_capabilities_on_fabric_spark(cap, engine):
    a = availability(cap, FABRIC, "fabric")
    assert a["ok"] and a["code"] == "ok" and a["engine"]["engine"] == engine
    assert a["engine"]["classification"] == "remote" and a["engine"]["asks_before_running"]
    assert a["engine"]["where"] == "Fabric · Fabric capacity" and a["engine"]["preview"]


@pytest.mark.parametrize("cap, engine", [("sql.spark", "databricks-sql"), ("sql.databricks", "databricks-sql"),
                                         ("python", "databricks-connect"), ("pyspark", "databricks-connect")])
def test_databricks_picks_the_warehouse_for_sql_and_the_cluster_for_cells(cap, engine):
    a = availability(cap, DATABRICKS, "databricks")
    assert a["ok"] and a["engine"]["engine"] == engine and a["engine"]["billing"] == "databricks_dbu"
    assert "asks before it starts" in a["next_step"]


def test_snowflake_runs_its_sql_on_the_snowflake_sql_warehouse():
    a = availability("sql.snowflake", SNOWFLAKE, "snowflake")
    assert a["ok"] and a["code"] == "ok" and a["engine"]["engine"] == registry.SNOWFLAKE_SQL.id
    assert a["engine"]["billing"] == "snowflake_credits" and a["engine"]["asks_before_running"]
    assert "asks before it starts" in a["next_step"]


@pytest.mark.parametrize("cap", ["python"])
def test_snowflake_says_no_engine_is_built_and_names_the_planned_ones(cap):
    a = availability(cap, SNOWFLAKE, "snowflake")
    assert not a["ok"] and a["code"] == "not_built" and a["engine"] is None
    assert set(a["planned"]) == {registry.SNOWPARK_CONNECT.id}
    assert a["reason"].startswith("No engine in this version can run ") and a["reason"].endswith(" on Snowflake.")
    assert a["simulation"]["label"] == SIMULATED_LABEL


@pytest.mark.parametrize("cap, engine, native", [("sql.duckdb", "local-duckdb", True), ("python", "local-python", True),
                                                 ("sql.spark", "local-duckdb", False),
                                                 ("sql.databricks", "local-duckdb", False),
                                                 ("sql.snowflake", "local-duckdb", False),
                                                 ("pyspark", "local-python", False)])
def test_local_runtime_runs_on_this_pc_and_labels_platform_work_as_simulated(cap, engine, native):
    a = availability(cap, None, "local")
    assert a["ok"] and a["engine"]["engine"] == engine and a["engine"]["where"] == "This PC · no Fabric job"
    assert not a["engine"]["asks_before_running"] and a["simulation"] is None
    assert a["engine"]["label"] == (None if native else SIMULATED_LABEL)
    if not native:
        assert "isn't its runtime" in a["next_step"]


def test_a_capability_with_no_engine_on_this_pc_says_where_it_can_run():
    a = availability("scala", None, "local")
    assert not a["ok"] and a["code"] == "no_local_engine"
    assert a["next_step"] == "Pick a Fabric connection to run a Scala cell in the cloud."


def test_a_local_only_capability_on_a_cloud_runtime_points_back_to_this_pc():
    a = availability("sql.duckdb", DATABRICKS, "databricks")
    assert not a["ok"] and a["code"] == "not_on_platform" and a["engine"] is None
    assert a["next_step"] == "Choose this PC as the runtime to run it."


def test_a_capability_the_platform_doesnt_offer_names_the_platforms_that_do():
    a = availability("pyspark", SNOWFLAKE, "snowflake")
    assert a["code"] == "not_on_platform"
    assert a["next_step"] == "Pick a Fabric or Databricks connection to run a PySpark cell in the cloud."


def test_a_capability_the_platform_offers_but_no_engine_runs_points_to_one_that_does():
    a = availability("scala", DATABRICKS, "databricks")
    assert a["code"] == "not_built" and a["simulation"] is None
    assert a["next_step"] == "Pick a Fabric connection to run a Scala cell in the cloud."


# ---- missing connection, another platform's connection, missing warehouse

@pytest.mark.parametrize("runtime", CLOUD)
def test_no_connection(runtime):
    cap = "python"
    a = availability(cap, None, runtime)
    assert not a["ok"] and a["code"] == "no_connection" and a["engine"] is None and a["platform"] is None
    name = cr.PLATFORM_TEXT[runtime]
    assert a["next_step"] == f"Pick a {name} connection, or add one in Settings > Connections."


@pytest.mark.parametrize("runtime, other", [("fabric", "databricks"), ("databricks", "snowflake"),
                                            ("snowflake", "fabric"), ("databricks", "fabric")])
def test_a_connection_to_another_platform(runtime, other):
    a = availability("python", CONNECTIONS[other], runtime)
    assert not a["ok"] and a["code"] == "wrong_platform" and a["engine"] is None
    assert a["reason"] == (f"This is a {cr.PLATFORM_TEXT[other]} connection, so it can't run a Python cell on "
                           f"{cr.PLATFORM_TEXT[runtime]}.")


def test_a_connection_without_a_platform():
    a = availability("python", {"host": "x"}, "databricks")
    assert a["code"] == "wrong_platform" and "doesn't say which platform" in a["reason"]


@pytest.mark.parametrize("cap", ["sql.spark", "sql.databricks"])
def test_databricks_without_a_warehouse(cap):
    conn = copy.deepcopy(DATABRICKS)
    conn["compute"]["warehouse_id"] = ""
    a = availability(cap, conn, "databricks")
    assert not a["ok"] and a["code"] == "missing" and a["missing"] == ["warehouse"] and a["engine"] is None
    assert a["next_step"] == "Add the warehouse to the connection, then try again."
    # The cluster isn't what SQL needs, so it doesn't stand in for the warehouse.
    assert conn["compute"]["cluster_id"]


def test_databricks_without_a_cluster_for_a_cell():
    conn = copy.deepcopy(DATABRICKS)
    conn["compute"]["cluster_id"] = ""
    a = availability("pyspark", conn, "databricks")
    assert a["code"] == "missing" and a["missing"] == ["cluster"]
    assert availability("sql.databricks", conn, "databricks")["ok"]   # SQL still has its warehouse


def test_snowflake_without_a_warehouse_for_sql():
    a = availability("sql.snowflake", {**SNOWFLAKE, "warehouse": ""}, "snowflake")
    assert not a["ok"] and a["code"] == "missing" and a["missing"] == ["warehouse"] and a["engine"] is None
    assert a["next_step"] == "Add the warehouse to the connection, then try again."
    assert availability("sql.snowflake", SNOWFLAKE, "snowflake")["missing"] == []


def test_fabric_without_a_workspace_or_lakehouse():
    a = availability("pyspark", {"platform": "fabric", "workspace": {"id": "ws-1"}}, "fabric")
    assert a["code"] == "missing" and a["missing"] == ["lakehouse"]
    assert a["next_step"] == "Attach a lakehouse to this notebook, then try again."
    both = availability("pyspark", {"platform": "fabric"}, "fabric")
    assert both["missing"] == ["workspace", "lakehouse"]


def test_profile_connections_as_connprofiles_fills_them_in():
    """A connection straight from a saved profile: defaults leave the compute empty, so it says so."""
    p = connprofiles.normalize({"name": "x", "kind": "hybrid", "connections": [
        {"platform": "databricks"}, {"platform": "snowflake"}, {"platform": "fabric"}]})
    dbx, sf, fab = p["connections"]
    assert availability("sql.databricks", dbx, "databricks")["missing"] == ["warehouse"]
    assert availability("sql.snowflake", sf, "snowflake")["missing"] == ["warehouse"]
    assert availability("python", fab, "fabric")["missing"] == ["workspace", "lakehouse"]
    cli = connprofiles.connection_from_cli_profile({"name": "DEV", "host": "https://adb-1.azuredatabricks.net",
                                                    "warehouse_id": "wh-9"})
    assert availability("sql.spark", cli, "databricks")["ok"]


# ---- the local option is labelled and never the answer to a cloud request

def test_a_cloud_request_is_never_answered_with_a_local_engine():
    for a in _all_answers():
        if a["runtime"] != "local" and a["engine"] is not None:
            assert registry.ENGINES[a["engine"]["engine"]].remote, a
            assert a["engine"]["classification"] == "remote"


def test_the_simulation_is_a_separate_labelled_option():
    for a in _all_answers():
        sim = a["simulation"]
        if a["runtime"] == "local":
            assert sim is None
            continue
        if sim is not None:
            assert sim["label"] == SIMULATED_LABEL
            assert not registry.ENGINES[sim["engine"]].remote and sim["classification"] != "remote"
            assert a["engine"] is None or a["engine"]["engine"] != sim["engine"]


def test_when_the_cloud_cant_run_it_the_answer_is_not_ok_even_with_a_simulation():
    a = availability("python", SNOWFLAKE, "snowflake")
    assert a["simulation"]["engine"] == "local-python" and a["simulation"]["classification"] == "native_local"
    assert not a["ok"] and a["engine"] is None
    conn = copy.deepcopy(DATABRICKS)
    conn["compute"]["warehouse_id"] = ""
    b = availability("sql.databricks", conn, "databricks")
    assert b["simulation"]["engine"] == "local-duckdb" and not b["ok"] and b["engine"] is None


def test_the_answer_follows_the_descriptors(monkeypatch):
    """Nothing is hard-coded: take Fabric Spark's Scala away and Fabric can't run Scala."""
    import dataclasses
    fabric = registry.ENGINES["fabric-spark"]
    langs = {k: v for k, v in fabric.languages.items() if k != "scala"}
    monkeypatch.setitem(registry.ENGINES, "fabric-spark", dataclasses.replace(fabric, languages=langs))
    a = availability("scala", FABRIC, "fabric")
    assert not a["ok"] and a["code"] == "not_built"


# ---- every message is a plain sentence with a next step

def test_every_message_is_a_plain_sentence_with_a_next_step():
    for a in _all_answers():
        assert a["next_step"], a
        texts = [a["next_step"]] + ([a["reason"]] if not a["ok"] else [])
        if not a["ok"]:
            assert a["reason"], a
        else:
            assert a["reason"] == ""
        for text in texts:
            assert ":" not in text and ";" not in text, text
            assert text[0].isupper() and text.endswith("."), text
            assert "  " not in text and "\n" not in text, text


def test_unknown_inputs_are_refused():
    with pytest.raises(ValueError, match="Unknown capability"):
        availability("sql.oracle", None, "local")
    with pytest.raises(ValueError, match="Unknown runtime"):
        availability("python", None, "aws")


def test_pure_it_doesnt_change_the_connection():
    conn = copy.deepcopy(DATABRICKS)
    availability("sql.spark", conn, "databricks")
    assert conn == DATABRICKS


# ---- review round (Fifth quality's surviving mutants)

def test_engines_rank_strongest_support_first_and_keep_registry_order_between_equals():
    import fabric_desktop.availability as av
    cap = next(c for c in cr.CAPABILITIES if c.id == "sql.spark")
    engines = [registry.ENGINES["local-duckdb"], registry.ENGINES["fabric-spark"], registry.ENGINES["databricks-sql"]]
    assert [e.id for e in av._ranked(cap, engines)] == ["fabric-spark", "databricks-sql", "local-duckdb"]


def test_a_field_of_only_spaces_reads_as_missing():
    a = availability("sql.snowflake", {**SNOWFLAKE, "warehouse": "   "}, "snowflake")
    assert a["code"] == "missing" and a["missing"] == ["warehouse"]
    # ...and a blank field doesn't hide the same value kept under its other name.
    assert availability("sql.snowflake", {**SNOWFLAKE, "warehouse": "  ", "warehouse_id": "DEV_WH"}, "snowflake")["ok"]


def test_not_built_also_asks_for_what_the_planned_engine_will_need():
    a = availability("python", {"platform": "snowflake", "account": "org-acct"}, "snowflake")
    assert a["code"] == "not_built" and a["missing"] == ["warehouse"]
    assert a["next_step"].endswith(" Add the warehouse to the connection too, so the connection is ready when the engine arrives.")
    assert "too, so the connection is ready" not in availability("python", SNOWFLAKE, "snowflake")["next_step"]
