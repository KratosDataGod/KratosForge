"""Lineage Unity Catalog and Snowflake recorded, read with fake transports and joined to a project's (WR-1140)."""

import json

import pytest

from fabric_desktop.meta import external_lineage as xl
from fabric_desktop.service import Service


@pytest.fixture
def svc(tmp_path):
    s = Service(root=tmp_path / "app")
    s.meta_init(str(tmp_path / "crm"), "3")
    return s


def edit(svc, name, old, new):
    text = svc.meta_entity(name)["text"]
    assert old in text, old
    return svc.meta_save_entity(name, text.replace(old, new, 1))


def mirrors(svc, value):
    """Set bronze.orders' [source] mirrors, replacing any it has."""
    text = svc.meta_entity("bronze.orders")["text"]
    lines = [ln for ln in text.splitlines() if not ln.startswith("mirrors = ")]
    at = lines.index('files = "landing/orders/*.csv"') + 1
    return svc.meta_save_entity("bronze.orders", "\n".join([*lines[:at], f'mirrors = "{value}"', *lines[at:]]) + "\n")


# ---------- naming the platform table ----------

def test_parse_object_checks_each_platform_s_names():
    assert xl.parse_object("databricks:main.sales.orders") == ("databricks", "main.sales.orders")
    assert xl.parse_object(" Snowflake:sales_db.public.orders ") == ("snowflake", "SALES_DB.PUBLIC.ORDERS")
    for bad in ("main.sales.orders", "bigquery:a.b.c", "databricks:sales.orders", "databricks:a.b.c.d",
                "snowflake:A.B", 'snowflake:"a b".c.d', "snowflake:A.B.C;DROP", "snowflake:A.B\n.C", 7, None):
        with pytest.raises(xl.ExternalLineageError):
            xl.parse_object(bad)


def test_the_save_gate_reports_a_mirrors_it_can_t_read(svc):
    res = mirrors(svc, "databricks:orders")
    assert any("bronze.orders: [source] mirrors names 'orders', which isn't a Unity Catalog table name. "
               "Write it as catalog.schema.table." in e for e in res["errors"])
    res = mirrors(svc, "databricks:main.sales.orders")
    assert not [e for e in res["errors"] if "mirrors" in e]


def test_mirrors_goes_with_a_source_not_with_entities():
    assert xl.mirror_problems({"source": {"entity": "bronze.orders", "mirrors": "databricks:a.b.c"}}) == [(
        "mirrors names the platform table this entity's source copies, so it goes with a source "
        "(files, landing, table or link), not with entities it reads")]
    assert xl.mirror_problems({"source": {"table": "abfss://x", "mirrors": "databricks:a.b.c"}}) == []
    assert xl.mirror_problems({"source": {"table": "abfss://x"}}) == []


# ---------- Unity Catalog ----------

def fake_get(lineage):
    calls = []

    def get(path, params):
        calls.append((path, dict(params)))
        ups = lineage.get((params["table_name"], params["column_name"]), [])
        return {"upstream_cols": [{"catalog_name": t.split(".")[0], "schema_name": t.split(".")[1],
                                   "table_name": t.split(".")[2], "name": c} for t, c in ups]}
    return get, calls


def test_read_unity_walks_back_with_get_only():
    get, calls = fake_get({("main.sales.orders", "amount"): [("main.raw.orders", "amt")],
                           ("main.raw.orders", "amt"): [("main.raw.pos", "total"), ("main.raw.web", "total")]})
    out = xl.read_unity(get, {"main.sales.orders": ["amount"]})
    assert out == {"cut": False, "edges": [
        xl._edge("databricks", "main.raw.orders", "amt", "main.raw.pos", "total"),
        xl._edge("databricks", "main.raw.orders", "amt", "main.raw.web", "total"),
        xl._edge("databricks", "main.sales.orders", "amount", "main.raw.orders", "amt")]}
    assert {p for p, _ in calls} == {xl.COLUMN_LINEAGE}
    assert calls[0][1] == {"table_name": "main.sales.orders", "column_name": "amount"}


def test_read_unity_stops_at_its_limits_and_says_so():
    chain = {(f"c.s.t{i}", "x"): [(f"c.s.t{i + 1}", "x")] for i in range(20)}
    get, calls = fake_get(chain)
    out = xl.read_unity(get, {"c.s.t0": ["x"]}, max_hops=3)
    assert out["cut"] is True and len(out["edges"]) == 3 and len(calls) == 3
    get, calls = fake_get(chain)
    out = xl.read_unity(get, {"c.s.t0": ["x"]}, max_calls=2)
    assert out["cut"] is True and len(calls) == 2


def test_read_unity_ends_on_a_cycle_and_skips_odd_answers():
    get, calls = fake_get({("c.s.a", "x"): [("c.s.b", "x")], ("c.s.b", "x"): [("c.s.a", "x")]})
    out = xl.read_unity(get, {"c.s.a": ["x"]})
    assert out["cut"] is False and len(out["edges"]) == 2 and len(calls) == 2

    def odd(path, params):
        return {"upstream_cols": ["x", {"catalog_name": "c"}, {"catalog_name": "c", "schema_name": "s",
                                                                "table_name": "a/b", "name": "x"}]}
    assert xl.read_unity(odd, {"c.s.a": ["x"]}) == {"edges": [], "cut": False}
    assert xl.read_unity(lambda p, q: None, {"c.s.a": ["x"]}) == {"edges": [], "cut": False}


# ---------- Snowflake ----------

def test_the_access_history_select_binds_every_name():
    sql, binds = xl.snowflake_sql(["SALES_DB.PUBLIC.ORDERS"], 30)
    assert "SALES_DB" not in sql and "30" not in sql
    assert sql.lstrip().upper().startswith("SELECT") and "SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY" in sql
    assert binds == [30, "SALES_DB.PUBLIC.ORDERS"]
    for bad in ([], ["A.B.C"] * (xl.MAX_OBJECTS + 1)):
        with pytest.raises(xl.ExternalLineageError):
            xl.snowflake_sql(bad, 30)
    for days in (0, xl.MAX_DAYS + 1, True, "30"):
        with pytest.raises(xl.ExternalLineageError):
            xl.snowflake_sql(["A.B.C"], days)
    with pytest.raises(xl.ExternalLineageError):
        xl.snowflake_sql(["A.B.C') OR 1=1 --"], 30)


def test_read_snowflake_walks_back_one_select_per_hop():
    history = {"DB.S.ORDERS": [("AMOUNT", "DB.RAW.ORDERS", "AMT"), ("OTHER", "DB.RAW.X", "Y")],
               "DB.RAW.ORDERS": [("AMT", "DB.RAW.POS", "TOTAL")]}
    runs = []

    def run(sql, binds):
        runs.append(binds)
        return [{"target_object": o, "target_column": c, "source_object": so, "source_column": sc}
                for o in binds[1:] for c, so, sc in history.get(o, [])]
    out = xl.read_snowflake(run, {"db.s.orders": ["amount"]}, days=7)
    assert out == {"cut": False, "edges": [
        xl._edge("snowflake", "DB.RAW.ORDERS", "AMT", "DB.RAW.POS", "TOTAL"),
        xl._edge("snowflake", "DB.S.ORDERS", "AMOUNT", "DB.RAW.ORDERS", "AMT")]}
    assert runs == [[7, "DB.S.ORDERS"], [7, "DB.RAW.ORDERS"], [7, "DB.RAW.POS"]]


def test_read_snowflake_skips_names_it_can_t_follow():
    def run(sql, binds):
        return [{"target_object": "DB.S.T", "target_column": "A", "source_object": '"db"."odd name".t',
                 "source_column": "B"}, "junk", {"target_object": None}]
    assert xl.read_snowflake(run, {"DB.S.T": ["A"]}) == {"edges": [], "cut": False}


# ---------- the snapshot and the join ----------

def test_a_snapshot_is_kept_on_this_pc_not_in_the_project(svc, tmp_path):
    project = svc._project()
    path = xl.save_snapshot(project, "databricks", {"edges": [xl._edge("databricks", "a.b.c", "x", "a.b.d", "y")]})
    assert path.is_relative_to(project.local_data) and "external_lineage" in path.parts
    snap = xl.load_snapshot(project, "databricks")
    assert snap["edges"] == [xl._edge("databricks", "a.b.c", "x", "a.b.d", "y")] and snap["read_at"]
    assert not list(path.parent.glob("*.tmp"))


def test_a_snapshot_is_read_back_as_untrusted(svc):
    project = svc._project()
    path = xl.snapshot_path(project, "snowflake")
    path.parent.mkdir(parents=True, exist_ok=True)
    good = xl._edge("snowflake", "A.B.C", "X", "A.B.D", "Y")
    path.write_text(json.dumps({"version": 1, "platform": "snowflake", "read_at": "2026-12-20T00:00:00+00:00",
                                "edges": [good, {**good, "platform": "databricks"}, {**good, "column": "x\n"},
                                          {**good, "column": "z" * 300}, "junk"]}))
    assert xl.load_snapshot(project, "snowflake")["edges"] == [good]
    path.write_text("{not json")
    assert xl.load_snapshot(project, "snowflake") is None
    path.write_text("[" * 100_000 + "]" * 100_000)  # nested too deep for json to read
    assert xl.load_snapshot(project, "snowflake") is None
    path.write_text(json.dumps({"version": 2, "platform": "snowflake", "edges": [good]}))
    assert xl.load_snapshot(project, "snowflake") is None
    with pytest.raises(xl.ExternalLineageError):
        xl.snapshot_path(project, "../x")


def test_lineage_carries_on_into_the_platform_with_where_it_came_from(svc):
    mirrors(svc, "databricks:main.sales.orders")
    project = svc._project()
    xl.save_snapshot(project, "databricks", {"cut": True, "edges": [
        xl._edge("databricks", "main.sales.orders", "amount", "main.raw.orders", "amt"),
        xl._edge("databricks", "main.raw.orders", "amt", "main.raw.pos", "total")]})
    up = svc.meta_lineage("silver.orders", "amount")["upstream"]
    plat = [s for s in up if s["how"] == "platform"]
    assert [(s["entity"], s["column"]) for s in plat] == [("main.sales.orders", "amount"), ("main.raw.orders", "amt")]
    assert plat[0]["platform"] == "databricks" and plat[0]["label"] == "recorded"
    assert plat[0]["inputs"] == [{"origin": "databricks", "value": "main.raw.orders", "column": "amt"}]
    assert plat[0]["note"].startswith("Recorded by Unity Catalog lineage, read 20")
    assert plat[0]["note"].endswith("that read stopped at a limit, so there may be more")
    # the project's own steps come first and are unchanged
    assert [(s["entity"], s["how"]) for s in up if s["how"] != "platform"] == [
        ("silver.orders", "source"), ("bronze.orders", "source")]


def test_no_mirrors_or_no_snapshot_means_no_platform_steps(svc):
    project = svc._project()
    xl.save_snapshot(project, "databricks", {"edges": [xl._edge("databricks", "main.sales.orders", "amount", "a.b.c", "x")]})
    assert not [s for s in svc.meta_lineage("silver.orders", "amount")["upstream"] if s["how"] == "platform"]
    mirrors(svc, "snowflake:DB.S.ORDERS")
    assert not [s for s in svc.meta_lineage("silver.orders", "amount")["upstream"] if s["how"] == "platform"]


def test_snowflake_steps_match_names_without_case(svc):
    mirrors(svc, "snowflake:db.s.orders")
    xl.save_snapshot(svc._project(), "snowflake", {"edges": [xl._edge("snowflake", "DB.S.ORDERS", "AMOUNT", "DB.RAW.O", "AMT")]})
    plat = [s for s in svc.meta_lineage("silver.orders", "amount")["upstream"] if s["how"] == "platform"]
    assert [(s["entity"], s["column"], s["platform"]) for s in plat] == [("DB.S.ORDERS", "AMOUNT", "snowflake")]
    assert plat[0]["note"].startswith("Recorded by Snowflake access history")


def test_one_lineage_answer_reads_each_snapshot_once(svc, monkeypatch):
    mirrors(svc, "databricks:main.sales.orders")
    xl.save_snapshot(svc._project(), "databricks", {"edges": [xl._edge("databricks", "main.sales.orders", "amount", "a.b.c", "x")]})
    reads = []
    real = xl.load_snapshot
    monkeypatch.setattr(xl, "load_snapshot", lambda p, plat: reads.append(plat) or real(p, plat))
    svc.meta_lineage("gold.fact_sales", "net_amount")  # reaches bronze.orders through amount and discount
    assert reads == ["databricks"]
