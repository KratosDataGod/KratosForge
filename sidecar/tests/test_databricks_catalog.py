"""Unity Catalog browser (DBX-002, engine side, read only) against a fake of the Unity Catalog API:
nothing reaches a workspace, every request is a GET, lists page with max_results and page_token up to a
cap and say when they were cut, names are checked and percent-encoded, and a workspace name is never
taken for this PC's."""

from __future__ import annotations

import json
from urllib.parse import unquote

import pytest

from fabric_desktop.engines import databricks_auth as dba
from fabric_desktop.engines import databricks_catalog as uc
from fabric_desktop.engines import databricks_sql as dbsql

HOST = "https://adb-1234567890123456.7.azuredatabricks.net"
TOKEN = "eyJ" + "hbGciOiJSUzI1NiJ9" + ".eyJ" + "zdWIiOiIxIn0" + "." + "c2lnbmF0dXJl" * 3


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body if body is not None else {}
        self.content = json.dumps(self._body).encode()

    def json(self):
        return self._body


def table(name, table_type="MANAGED", **kw):
    return {"name": name, "catalog_name": "main", "schema_name": "default", "full_name": f"main.default.{name}",
            "table_type": table_type, "data_source_format": "DELTA"} | kw


class FakeUnityCatalog:
    """Answers the Unity Catalog list GETs, ``per_page`` items to a page, and the table GET from
    ``details`` (keyed by the raw path after /tables/). ``refuse`` maps a path to (status, error_code)."""

    def __init__(self, catalogs=(), schemas=(), tables=(), volumes=(), details=None, per_page=1000,
                 refuse=None, loop_token=False):
        self.calls = []
        self.lists = {uc.CATALOGS: ("catalogs", list(catalogs)), uc.SCHEMAS: ("schemas", list(schemas)),
                      uc.TABLES: ("tables", list(tables)), uc.VOLUMES: ("volumes", list(volumes))}
        self.details = details or {}
        self.per_page = per_page
        self.refuse = refuse or {}
        self.loop_token = loop_token

    def request(self, method, url, headers=None, timeout=None, json=None, params=None, **kw):
        assert url.startswith(HOST)
        path = url[len(HOST):]
        self.calls.append((method, path, dict(params or {})))
        assert headers["Authorization"] == f"Bearer {TOKEN}"
        if path in self.refuse:
            status, code = self.refuse[path]
            return Resp(status, {"error_code": code, "message": f"{code} for token {TOKEN}"})
        if path.startswith(uc.TABLES + "/"):
            raw = path[len(uc.TABLES) + 1:]
            return Resp(body=self.details[raw]) if raw in self.details else Resp(404, {"error_code": "TABLE_DOES_NOT_EXIST",
                                                                                       "message": "no such table"})
        if path not in self.lists:
            return Resp(404, {"message": "no such path"})
        key, items = self.lists[path]
        start = int((params or {}).get("page_token", "p0")[1:])
        body = {key: items[start:start + self.per_page]}
        if self.loop_token:
            body["next_page_token"] = "p0"
        elif start + self.per_page < len(items):
            body["next_page_token"] = f"p{start + self.per_page}"
        return Resp(body=body)


def tokens(sign_in_again=""):
    return dba.TokenProvider(HOST, lambda: (TOKEN, None), "test", sign_in_again=sign_in_again)


def browser(ws, **kw):
    return uc.Browser(dbsql.Client(tokens(), ws, sleep=lambda s: None), **kw)


# --- read only ---------------------------------------------------------------------------------

def test_no_non_get_request_is_ever_sent():
    sent = []

    class NoWrites(dbsql.Client):
        def _call(self, method, path, repeatable=None, **kwargs):
            sent.append(method)
            assert method == "GET", f"{method} {path}"
            return super()._call(method, path, repeatable, **kwargs)

    ws = FakeUnityCatalog([{"name": "main"}], [{"name": "default"}], [table("t"), table("v", "VIEW")],
                          [{"name": "files", "volume_type": "MANAGED"}],
                          details={"main.default.t": table("t", columns=[])}, per_page=1)
    b = uc.Browser(NoWrites(tokens(), ws, sleep=lambda s: None))
    results = [b.catalogs(), b.schemas("main"), b.tables("main", "default"), b.volumes("main", "default"),
               b.columns("main.default.t")]
    assert all(r["ok"] and r["started"] is False for r in results)
    assert set(sent) == {"GET"} and len(sent) == len(ws.calls) == 6
    assert {m for m, _, _ in ws.calls} == {"GET"}
    assert all(p.startswith(uc.UC + "/") for _, p, _ in ws.calls)


def test_the_module_has_no_write_call():
    import inspect
    source = inspect.getsource(uc)
    for word in ("_call(", "submit(", "workspace_", "stop_warehouse", "terminate_cluster", '"POST"', '"PATCH"',
                 '"DELETE"', '"PUT"', "requests."):
        assert word not in source, word


# --- paging and the cap -------------------------------------------------------------------------

def test_pages_are_followed_with_max_results_and_the_apis_token():
    ws = FakeUnityCatalog([{"name": f"c{i}"} for i in range(5)], per_page=2)
    result = browser(ws).catalogs()
    assert [c["name"] for c in result["value"]] == [f"c{i}" for i in range(5)]
    assert [q for _, _, q in ws.calls] == [{"max_results": "1000"}, {"max_results": "1000", "page_token": "p2"},
                                           {"max_results": "1000", "page_token": "p4"}]
    assert result["ok"] and not result["truncated"] and result["note"] == ""


def test_each_list_asks_for_a_page_no_larger_than_its_api_allows():
    ws = FakeUnityCatalog([], [], [], [])
    b = browser(ws)
    b.schemas("main"), b.tables("main", "default"), b.volumes("main", "default")
    sizes = {p: q["max_results"] for _, p, q in ws.calls}
    assert sizes == {uc.SCHEMAS: "1000", uc.TABLES: "50", uc.VOLUMES: "1000"}
    assert browser(FakeUnityCatalog(), cap=7)._list(uc.TABLES, "tables", {}) == ([], False)


def test_the_cap_stops_paging_and_says_the_list_was_cut():
    ws = FakeUnityCatalog(tables=[table(f"t{i}") for i in range(10)], per_page=2)
    result = browser(ws, cap=3).tables("main", "default")
    assert [t["name"] for t in result["value"]] == ["t0", "t1", "t2"] and result["truncated"]
    assert "Only the first 3 are shown" in result["note"] and "Catalog Explorer" in result["note"]
    assert len(ws.calls) == 2, "no page is read past the cap"
    assert all(q["max_results"] == "3" for _, _, q in ws.calls)


def test_a_list_that_exactly_fills_the_cap_is_whole():
    result = browser(FakeUnityCatalog([{"name": f"c{i}"} for i in range(4)], per_page=2), cap=4).catalogs()
    assert len(result["value"]) == 4 and not result["truncated"]


def test_a_full_cap_with_another_page_waiting_says_the_list_was_cut():
    ws = FakeUnityCatalog([{"name": f"c{i}"} for i in range(6)], per_page=2)
    result = browser(ws, cap=4).catalogs()
    assert len(result["value"]) == 4 and result["truncated"], "a next page after exactly the cap still means more exist"
    assert len(ws.calls) == 2, "the waiting page is not read"


def test_an_empty_page_with_a_token_is_followed():
    class EmptyFirst(FakeUnityCatalog):
        def request(self, method, url, params=None, **kw):
            if not (params or {}).get("page_token"):
                self.calls.append((method, url[len(HOST):], dict(params or {})))
                return Resp(body={"schemas": [], "next_page_token": "p0"})
            return super().request(method, url, params=params, **kw)

    result = browser(EmptyFirst(schemas=[{"name": "a"}])).schemas("main")
    assert result["ok"] and [s["name"] for s in result["value"]] == ["a"]


def test_a_token_sent_twice_stops_paging_with_a_message():
    result = browser(FakeUnityCatalog([{"name": "a"}, {"name": "b"}], per_page=1, loop_token=True)).catalogs()
    assert not result["ok"] and "same next page twice" in result["error"]


def test_a_cap_under_one_is_refused():
    with pytest.raises(ValueError):
        uc.Browser(dbsql.Client(tokens(), FakeUnityCatalog()), cap=0)


# --- catalogs, schemas, tables and views, volumes, columns -----------------------------------------

def test_catalogs_and_schemas_carry_their_full_names_and_are_sorted():
    ws = FakeUnityCatalog([{"name": "samples", "catalog_type": "SYSTEM_CATALOG"}, {"name": "main", "comment": "x"}],
                          [{"name": "sales"}, {"name": "default"}])
    b = browser(ws)
    cats = b.catalogs()["value"]
    assert [c["name"] for c in cats] == ["main", "samples"]
    assert cats[1]["type"] == "SYSTEM_CATALOG" and cats[0]["comment"] == "x" and cats[0]["kind"] == "catalog"
    schemas = b.schemas("main")
    assert [(s["full_name"], s["sql"]) for s in schemas["value"]] == [("main.default", "`main`.`default`"),
                                                                     ("main.sales", "`main`.`sales`")]
    assert ws.calls[-1][2]["catalog_name"] == "main"


@pytest.mark.parametrize(("table_type", "kind"), [
    ("MANAGED", "table"), ("EXTERNAL", "table"), ("STREAMING_TABLE", "table"), ("FOREIGN", "table"),
    ("MANAGED_SHALLOW_CLONE", "table"), ("EXTERNAL_SHALLOW_CLONE", "table"),
    ("VIEW", "view"), ("MATERIALIZED_VIEW", "view"), ("METRIC_VIEW", "view"),
    ("SOMETHING_NEW", "unknown"), ("", "unknown")])
def test_table_type_tells_views_from_tables_and_never_guesses(table_type, kind):
    row = browser(FakeUnityCatalog(tables=[table("x", table_type)])).tables("main", "default")["value"][0]
    assert row["kind"] == kind and row["table_type"] == table_type


def test_a_schema_lists_its_tables_and_views_apart():
    ws = FakeUnityCatalog(tables=[table("orders"), table("orders_v", "VIEW"), table("daily", "MATERIALIZED_VIEW")])
    result = browser(ws).tables("main", "default")
    assert {t["name"]: t["kind"] for t in result["value"]} == {"orders": "table", "orders_v": "view", "daily": "view"}
    assert result["value"][1]["format"] == "DELTA" and result["value"][1]["full_name"] == "main.default.orders"
    assert ws.calls[0][2] == {"catalog_name": "main", "schema_name": "default", "max_results": "50",
                              "omit_columns": "true", "omit_properties": "true"}


def test_volumes_are_listed_per_schema():
    ws = FakeUnityCatalog(volumes=[{"name": "raw", "volume_type": "EXTERNAL"}, {"name": "landing", "volume_type": "MANAGED"}])
    result = browser(ws).volumes("main", "sales")
    assert [(v["name"], v["volume_type"], v["kind"], v["full_name"]) for v in result["value"]] == [
        ("landing", "MANAGED", "volume", "main.sales.landing"), ("raw", "EXTERNAL", "volume", "main.sales.raw")]
    assert ws.calls == [("GET", uc.VOLUMES, {"catalog_name": "main", "schema_name": "sales", "max_results": "1000"})]


def test_columns_come_from_the_tables_get_in_their_order():
    detail = table("orders", columns=[
        {"name": "amount", "type_text": "decimal(10,2)", "type_name": "DECIMAL", "position": 1, "nullable": True},
        {"name": "id", "type_text": "bigint", "type_name": "LONG", "position": 0, "nullable": False, "comment": "key"},
        {"name": "note", "type_name": "STRING", "position": 2}])
    ws = FakeUnityCatalog(details={"main.default.orders": detail})
    result = browser(ws).columns("orders")
    assert ws.calls == [("GET", f"{uc.TABLES}/main.default.orders", {})], "completed with the session's main.default"
    value = result["value"]
    assert value["kind"] == "table" and value["full_name"] == "main.default.orders"
    assert [(c["name"], c["type"], c["nullable"], c["position"]) for c in value["columns"]] == [
        ("id", "bigint", False, 0), ("amount", "decimal(10,2)", True, 1), ("note", "STRING", True, 2)]
    assert value["columns"][0]["comment"] == "key"


def test_a_views_columns_say_it_is_a_view():
    ws = FakeUnityCatalog(details={"sales.q.v": table("v", "VIEW", columns=[{"name": "a", "type_text": "int"}])})
    value = browser(ws).columns("sales.q.v")["value"]
    assert value["kind"] == "view" and value["columns"][0]["position"] == 0


def test_a_missing_table_says_what_to_check():
    result = browser(FakeUnityCatalog()).columns("main.default.gone")
    assert not result["ok"] and result["status"] == 404
    assert "Check the catalog and schema names." in result["error"]


# --- names ---------------------------------------------------------------------------------------

def test_an_odd_name_is_percent_encoded_part_by_part_in_the_path():
    odd = "sales#2026?q=1&x%20`tick`-é"
    ws = FakeUnityCatalog(details={})
    browser(ws).columns(f"`main`.`default`.`{odd.replace('`', '``')}`")
    (_, path, params), = ws.calls
    raw = path[len(uc.TABLES) + 1:]
    assert params == {} and "?" not in path and "#" not in path and "&" not in path and " " not in path
    assert raw.count(".") == 2 and "/" not in raw
    assert [unquote(p) for p in raw.split(".")] == ["main", "default", odd]


def test_names_in_query_parameters_are_left_to_the_http_client_unchanged():
    ws = FakeUnityCatalog(tables=[])
    browser(ws).tables("cat-1", "sch_é")
    assert ws.calls[0][2]["catalog_name"] == "cat-1" and ws.calls[0][2]["schema_name"] == "sch_é"


@pytest.mark.parametrize("name", ["main.default.a/b", "main.default.a b", "main.default.a\nb", "main.default.a\x7f",
                                  "main..t", "main.default.", "a.b.c.d", "`main.default.t", "main.default.`a.b`",
                                  "main.default." + "x" * 256, "main.default.../../x"])
def test_a_name_unity_catalog_cant_hold_is_refused_before_anything_is_sent(name):
    ws = FakeUnityCatalog()
    result = browser(ws).columns(name)
    assert not result["ok"] and ws.calls == [] and result["error"].startswith("Nothing was sent.")
    message = result["error"].split("'")[0]
    assert ":" not in message and ";" not in message


@pytest.mark.parametrize(("catalog", "schema"), [("", "s"), ("c", ""), ("a/b", "s"), ("c", "s/../x"), ("c", "a b")])
def test_a_bad_catalog_or_schema_is_refused_before_anything_is_sent(catalog, schema):
    ws = FakeUnityCatalog()
    b = browser(ws)
    for result in (b.tables(catalog, schema), b.volumes(catalog, schema)):
        assert not result["ok"] and result["error"].startswith("Nothing was sent.")
    if not catalog or "/" in catalog:
        assert not b.schemas(catalog)["ok"]
    assert ws.calls == []


def test_three_part_names_and_backtick_quoting():
    assert uc.parse("t").dotted == "main.default.t"
    assert uc.parse("s.t").dotted == "main.s.t"
    assert uc.parse("t", "dev", "raw").dotted == "dev.raw.t"
    full = uc.parse("`my-cat`.`sch`.`we``ird`")
    assert (full.catalog, full.schema, full.name) == ("my-cat", "sch", "we`ird")
    assert full.sql == "`my-cat`.`sch`.`we``ird`"
    assert uc.parse(full.sql) == full, "the quoted form reads back as the same name"
    assert uc.quote_part("a`b") == "`a``b`"


# --- this PC and the workspace are never one ----------------------------------------------------

def test_main_default_t_on_this_pc_is_never_the_workspaces_table():
    rel = uc.relation("t", HOST)
    assert rel["name"] == "main.default.t" and rel["same_object"] is False
    assert rel["workspace"]["key"] != rel["this_pc"]["key"]
    assert rel["workspace"]["where"] == uc.WORKSPACE and rel["this_pc"]["where"] == uc.THIS_PC
    assert "never the workspace's" in rel["this_pc"]["meaning"] and rel["this_pc"]["host"] == ""
    assert HOST in rel["workspace"]["key"] and HOST not in rel["this_pc"]["key"]


def test_every_listed_row_is_marked_as_the_workspaces():
    ws = FakeUnityCatalog([{"name": "main"}], [{"name": "default"}], [table("t")], [{"name": "v"}],
                          details={"main.default.t": table("t", columns=[])})
    b = browser(ws)
    rows = [*b.catalogs()["value"], *b.schemas("main")["value"], *b.tables("main", "default")["value"],
            *b.volumes("main", "default")["value"], b.columns("main.default.t")["value"]]
    assert all(r["where"] == uc.WORKSPACE and r["key"] == uc.key(uc.WORKSPACE, r["full_name"], HOST) for r in rows)
    assert rows[2]["key"] != uc.key(uc.THIS_PC, "main.default.t")


@pytest.mark.parametrize(("where", "host"), [(uc.WORKSPACE, ""), (uc.THIS_PC, HOST), ("cloud", HOST)])
def test_a_key_needs_its_place_and_host_to_match(where, host):
    with pytest.raises(ValueError):
        uc.key(where, "main.default.t", host)


def test_the_session_default_is_main_default_as_the_backlog_says():
    assert (uc.SESSION_CATALOG, uc.SESSION_SCHEMA) == ("main", "default")


# --- refusals -----------------------------------------------------------------------------------

def test_a_401_gives_the_native_reason_and_a_next_step_without_the_token():
    ws = FakeUnityCatalog([{"name": "main"}], refuse={uc.CATALOGS: (401, "UNAUTHENTICATED")})
    result = browser(ws).catalogs()
    assert not result["ok"] and not result["signed_in"] and result["status"] == 401
    assert "HTTP 401" in result["error"] and "Sign in again." in result["error"]
    assert TOKEN not in json.dumps(result)


def test_a_401_with_the_profiles_own_sign_in_step():
    ws = FakeUnityCatalog([{"name": "main"}], refuse={uc.CATALOGS: (401, "UNAUTHENTICATED")})
    result = uc.Browser(dbsql.Client(tokens("Run databricks auth login --profile dev."), ws)).catalogs()
    assert "databricks auth login --profile dev" in result["error"] and TOKEN not in json.dumps(result)


def test_a_403_gives_the_native_reason_and_a_next_step_without_the_token():
    ws = FakeUnityCatalog(tables=[table("t")], refuse={uc.TABLES: (403, "PERMISSION_DENIED")})
    result = browser(ws).tables("main", "default")
    assert result["signed_in"] and not result["ok"] and result["status"] == 403
    assert result["error"].startswith("Couldn't read the tables in main.default. Databricks refused the request (HTTP 403).")
    assert "PERMISSION_DENIED" in result["error"] and "Ask for USE CATALOG and USE SCHEMA" in result["error"]
    assert TOKEN not in json.dumps(result)


def test_a_403_on_columns_names_the_table():
    ws = FakeUnityCatalog(refuse={f"{uc.TABLES}/main.default.t": (403, "PERMISSION_DENIED")})
    result = browser(ws).columns("t")
    assert result["error"].startswith("Couldn't read the columns of t.") and TOKEN not in json.dumps(result)


def test_a_failed_sign_in_says_so_and_sends_nothing():
    def fail():
        raise dba.DatabricksAuthError("Sign in with databricks auth login first.")

    ws = FakeUnityCatalog([{"name": "main"}])
    result = uc.Browser(dbsql.Client(dba.TokenProvider(HOST, fail, "test"), ws)).catalogs()
    assert not result["signed_in"] and ws.calls == [] and "databricks auth login" in result["error"]


@pytest.mark.parametrize("body", [[1, 2], {"catalogs": {"a": 1}}, {"catalogs": ["not an object"]}])
def test_an_odd_reply_is_a_message_not_a_crash(body):
    class Odd(FakeUnityCatalog):
        def request(self, method, url, **kw):
            self.calls.append((method, url, {}))
            return Resp(body=body)

    result = browser(Odd()).catalogs()
    assert not result["ok"] and "shape KratosForge doesn't know" in result["error"] and "Try again" in result["error"]


def test_messages_have_no_colon_or_semicolon_reveals():
    b = browser(FakeUnityCatalog([{"name": f"c{i}"} for i in range(3)], per_page=1))
    notes = [b.catalogs()["note"], uc.relation("t", "adb.example")["this_pc"]["meaning"]]
    b.cap = 1
    notes.append(b.catalogs()["note"])
    for name in ("a/b", "", "a.b.c.d", "`x"):
        notes.append(b.columns(name)["error"].split("'")[0])
    for note in notes:
        assert ":" not in note and ";" not in note, note
