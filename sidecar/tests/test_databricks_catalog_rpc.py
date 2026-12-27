"""The calls behind Workspaces > Databricks > Catalog (DBX-002), against a fake of the Unity Catalog and
Files APIs: lists and details are GETs only, a table's detail carries its owner, location and update
time, a volume's carries its path and top-level files, a refused catalog keeps its status for the
screen, and no token is ever in an answer."""

from __future__ import annotations

import json
from typing import Any

import pytest
from test_databricks_catalog import HOST, TOKEN, FakeUnityCatalog, Resp, table, tokens

from fabric_desktop import audit, server
from fabric_desktop import engines_service as es
from fabric_desktop.engines import databricks_catalog as uc
from fabric_desktop.engines import databricks_sql as dbsql

CONN = {"platform": "databricks", "id": "dev", "host": HOST, "method": "cli-profile"}
UPDATED = 1764137520000   # 2025-11-26T06:12:00Z


class FakeWorkspace(FakeUnityCatalog):
    """The Unity Catalog fake, plus one volume's GET and its directory listing."""

    def __init__(self, *args: Any, files: list[dict[str, Any]] | None = None, more_files: bool = False, **kw: Any) -> None:
        super().__init__(*args, **kw)
        self.files = files or []
        self.more_files = more_files

    def request(self, method: str, url: str, headers: Any = None, timeout: Any = None, json: Any = None,
                params: Any = None, **kw: Any) -> Resp:
        path = url[len(HOST):]
        if path == f"{uc.VOLUMES}/main.sales.landing":
            self.calls.append((method, path, dict(params or {})))
            return Resp(body={"name": "landing", "volume_type": "MANAGED", "owner": "data-eng",
                              "storage_location": "abfss://uc@contosolake.dfs.core.windows.net/landing"})
        if path == f"{uc.DIRECTORIES}/Volumes/main/sales/landing":
            self.calls.append((method, path, dict(params or {})))
            body: dict[str, Any] = {"contents": self.files}
            if self.more_files:
                body["next_page_token"] = "p1"
            return Resp(body=body)
        return super().request(method, url, headers=headers, timeout=timeout, json=json, params=params, **kw)


def workspace(**kw: Any) -> FakeWorkspace:
    return FakeWorkspace(
        [{"name": "main"}, {"name": "finance"}], [{"name": "sales"}, {"name": "default"}],
        [table("orders"), table("v_daily", "VIEW")], [{"name": "landing", "volume_type": "MANAGED"}],
        details={"main.sales.orders": table("orders", owner="data-eng", updated_at=UPDATED,
                                            storage_location="abfss://uc@contosolake.dfs.core.windows.net/orders",
                                            columns=[{"name": "order_id", "type_text": "bigint", "position": 0},
                                                     {"name": "order_date", "type_text": "date", "position": 1, "comment": "Partition"}])},
        refuse={uc.SCHEMAS: (403, "PERMISSION_DENIED")} if kw.pop("refuse_schemas", False) else None,
        files=[{"path": "/Volumes/main/sales/landing/orders.parquet", "name": "orders.parquet", "is_directory": False,
                "file_size": 222298112, "last_modified": UPDATED},
               {"path": "/Volumes/main/sales/landing/2026-11-22/", "name": "2026-11-22", "is_directory": True}], **kw)


class Svc(es.EnginesMixin):
    """The engine's mixin with one Databricks connection and a fake workspace."""

    def __init__(self, ws: FakeWorkspace, conn: dict[str, Any] | None = None) -> None:
        self.ws, self.conn = ws, conn or CONN

    def _connection(self, key: str) -> tuple[dict[str, Any], dict[str, Any], str]:
        return self.conn, {}, "Team"

    def _discovery_client(self, connection: dict[str, Any]) -> Any:
        return dbsql.Client(tokens(), self.ws, sleep=lambda s: None)


def test_the_lists_are_gets_and_say_where_they_come_from() -> None:
    ws = workspace()
    svc = Svc(ws)
    cats = svc.databricks_catalog("cli:dev")
    assert cats["ok"] and [c["name"] for c in cats["value"]] == ["finance", "main"] and cats["where"] == "workspace"
    tables = svc.databricks_catalog("cli:dev", "tables", "main", "sales")
    assert [(t["name"], t["kind"]) for t in tables["value"]] == [("orders", "table"), ("v_daily", "view")]
    vols = svc.databricks_catalog("cli:dev", "volumes", "main", "sales")
    assert vols["value"][0]["name"] == "landing"
    assert {m for m, _, _ in ws.calls} == {"GET"}


def test_a_tables_detail_has_owner_location_update_and_columns() -> None:
    out = Svc(workspace()).databricks_catalog_item("cli:dev", "main", "sales", "orders")
    v = out["value"]
    assert out["ok"] and v["owner"] == "data-eng" and v["format"] == "DELTA" and v["table_type"] == "MANAGED"
    assert v["location"].startswith("abfss://") and v["updated_at"] == "2025-11-26T06:12:00Z"
    assert [(c["name"], c["type"], c["comment"]) for c in v["columns"]] == [("order_id", "bigint", ""), ("order_date", "date", "Partition")]


def test_a_volumes_detail_has_its_path_and_top_level_files_folders_first() -> None:
    ws = workspace()
    out = Svc(ws).databricks_catalog_item("cli:dev", "main", "sales", "landing", volume=True)
    v = out["value"]
    assert out["ok"] and not out["truncated"] and v["path"] == "/Volumes/main/sales/landing" and v["owner"] == "data-eng"
    assert v["volume_type"] == "MANAGED"
    assert v["files"] == [{"name": "2026-11-22", "folder": True, "size": None, "modified": ""},
                          {"name": "orders.parquet", "folder": False, "size": 222298112, "modified": "2025-11-26T06:12:00Z"}]
    listing = [c for c in ws.calls if c[1].startswith(uc.DIRECTORIES)]
    assert listing == [("GET", f"{uc.DIRECTORIES}/Volumes/main/sales/landing", {"page_size": str(uc.FILES_CAP)})]


def test_more_files_than_shown_says_so() -> None:
    out = Svc(workspace(more_files=True)).databricks_catalog_item("cli:dev", "main", "sales", "landing", volume=True)
    assert out["ok"] and out["truncated"] and "Catalog Explorer" in out["note"]


def test_a_refused_catalog_keeps_its_status_and_never_the_token() -> None:
    out = Svc(workspace(refuse_schemas=True)).databricks_catalog("cli:dev", "schemas", "finance")
    assert not out["ok"] and out["status"] == 403 and out["signed_in"]
    assert TOKEN not in json.dumps(out)


def test_a_bad_name_sends_nothing() -> None:
    ws = workspace()
    out = Svc(ws).databricks_catalog_item("cli:dev", "main", "sales", "a/b", volume=True)
    assert not out["ok"] and out["error"].startswith("Nothing was sent.") and ws.calls == []


def test_only_known_kinds_and_databricks_connections() -> None:
    with pytest.raises(ValueError, match="catalogs, schemas, tables or volumes"):
        Svc(workspace()).databricks_catalog("cli:dev", "functions")
    with pytest.raises(ValueError, match="isn't a Databricks workspace connection"):
        Svc(workspace(), {"platform": "snowflake"}).databricks_catalog("profile:team:analytics")


def test_the_rpcs_are_listed_and_unaudited_reads() -> None:
    for name in ("databricks_catalog", "databricks_catalog_item"):
        assert name in server.METHODS and name in es.METHODS and name not in server.QUICK
        assert name in audit.READ_ONLY


@pytest.mark.parametrize("parts", [("main", "sales", None), ("main", "sa.les", "orders"), ("", "sales", "orders")])
def test_a_bad_name_part_is_refused_by_name_before_any_request(parts: tuple[Any, ...]) -> None:
    ws = workspace()
    with pytest.raises(uc.BadName, match="name"):
        Svc(ws).databricks_catalog_item("cli:dev", *parts)
    assert ws.calls == []


class Recorder:
    """A client stub for Browser: records each GET path and answers a volume and its listing."""

    host = HOST

    def __init__(self, files: list[dict[str, Any]] | None = None) -> None:
        self.paths: list[str] = []
        self.files = files or []

    def get(self, path: str, params: Any = None) -> dict[str, Any]:
        self.paths.append(path)
        return {"contents": self.files} if path.startswith(uc.DIRECTORIES) else {"name": "v", "owner": "o"}


def test_a_volume_name_with_query_or_fragment_characters_stays_in_the_path() -> None:
    rec = Recorder()
    out = uc.Browser(rec).volume("main", "sales", "a?x=1#b")
    assert out["ok"], out
    assert rec.paths == [f"{uc.VOLUMES}/main.sales.a%3Fx%3D1%23b", f"{uc.DIRECTORIES}/Volumes/main/sales/a%3Fx%3D1%23b"]


@pytest.mark.parametrize(("size", "when"), [(True, True), (-1, -1), ("12", "12"), (1.5, 10**20), (None, 0)])
def test_odd_sizes_and_times_show_blank(size: Any, when: Any) -> None:
    rec = Recorder([{"name": "f", "is_directory": False, "file_size": size, "last_modified": when}])
    files = uc.Browser(rec).volume("main", "sales", "landing")["value"]["files"]
    assert files == [{"name": "f", "folder": False, "size": None, "modified": ""}]
