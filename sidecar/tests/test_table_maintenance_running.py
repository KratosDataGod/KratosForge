"""WR-664: no table maintenance job starts in Fabric while another may be on the same table, since two
OPTIMIZE or VACUUM runs at once rewrite the same files. Fabric's list of a lakehouse's job runs doesn't say
which table a run is on, so a run this app started is matched by its own record, and a run started elsewhere
(another PC, a schedule, Fabric's own page) stops it. No request reaches Fabric: every answer is a fake."""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from fabric_desktop import app_settings, fabric_api, maintenance
from fabric_desktop.cloud_service import CloudMixin
from fabric_desktop.fabric_api import API, MAINTENANCE_BUSY, FabricClient, FabricError
from test_fabric_api import Resp

RUNS = f"{API}/workspaces/ws1/items/lh1/jobs/instances"


class Fabric:
    """A lakehouse's job runs: a start adds a queued TableMaintenance run, as Fabric does, and ``others``
    are runs this app didn't start. ``list_status`` answers the list with that status instead."""

    def __init__(self, others=(), list_status=200):
        self.runs, self.list_status, self.calls, self.n = list(others), list_status, [], 0

    def request(self, method, url, **kwargs):
        self.calls.append((method, url))
        if method == "GET":
            if self.list_status != 200:
                return Resp(self.list_status, {"errorCode": "Forbidden", "message": "no access"})
            return Resp(200, {"value": [dict(r) for r in self.runs]})
        self.n += 1
        job = f"job-{self.n}"
        self.runs.append({"id": job, "jobType": "TableMaintenance", "status": "NotStarted"})
        return Resp(202, headers={"Location": f"{url}/{job}"})

    def starts(self):
        return [url for method, url in self.calls if method == "POST"]


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(app_settings, "value", lambda key: True if key == "allow_fabric_runs" else None)
    monkeypatch.setattr(fabric_api, "_MAINTENANCE_STARTED", {})


def client(fabric):
    return FabricClient(lambda: "tok", session=fabric, sleep=lambda s: None)


def test_a_table_with_its_maintenance_still_running_starts_nothing():
    fabric = Fabric()
    c = client(fabric)
    assert c.run_table_maintenance("ws1", "lh1", "orders", "dbo") == "job-1"
    with pytest.raises(FabricError) as exc:
        c.run_table_maintenance("ws1", "lh1", "orders", "dbo", optimize=False)
    assert exc.value.code == MAINTENANCE_BUSY
    assert str(exc.value) == ("Table maintenance is already running on dbo.orders in Fabric, so nothing was started. "
                              "Try again once that run has finished.")
    assert len(fabric.starts()) == 1
    assert fabric.calls[0] == ("GET", RUNS)  # the runs are read before the start


def test_the_same_table_spelled_in_another_case_is_the_same_table():
    fabric = Fabric()
    c = client(fabric)
    c.run_table_maintenance("ws1", "lh1", "Orders", "dbo")
    with pytest.raises(FabricError, match="already running on DBO.orders"):
        c.run_table_maintenance("ws1", "lh1", "orders", "DBO")


@pytest.mark.parametrize("status", ["NotStarted", "InProgress"])
def test_a_queued_or_running_job_counts(status):
    fabric = Fabric()
    c = client(fabric)
    c.run_table_maintenance("ws1", "lh1", "orders")
    fabric.runs[0]["status"] = status
    with pytest.raises(FabricError, match="already running on orders"):
        c.run_table_maintenance("ws1", "lh1", "orders")


@pytest.mark.parametrize("status", ["Completed", "Failed", "Cancelled", "Deduped"])
def test_once_its_run_has_ended_the_table_can_be_maintained_again(status):
    fabric = Fabric()
    c = client(fabric)
    c.run_table_maintenance("ws1", "lh1", "orders")
    fabric.runs[0]["status"] = status
    assert c.run_table_maintenance("ws1", "lh1", "orders") == "job-2"


def test_its_own_run_on_another_table_or_schema_doesnt_stop_the_next_table():
    fabric = Fabric()
    c = client(fabric)
    c.run_table_maintenance("ws1", "lh1", "orders", "dbo")
    assert c.run_table_maintenance("ws1", "lh1", "lines", "dbo") == "job-2"
    assert c.run_table_maintenance("ws1", "lh1", "orders", "gold") == "job-3"


def test_a_table_without_a_schema_is_the_dbo_table():
    fabric = Fabric()
    c = client(fabric)
    c.run_table_maintenance("ws1", "lh1", "orders")
    with pytest.raises(FabricError, match="already running on dbo.orders"):
        c.run_table_maintenance("ws1", "lh1", "orders", "dbo")


@pytest.mark.parametrize("status", ["NotStarted", "InProgress"])
def test_a_run_started_elsewhere_may_be_on_this_table_so_nothing_starts(status):
    fabric = Fabric(others=[{"id": "theirs", "jobType": "TableMaintenance", "status": status}])
    with pytest.raises(FabricError) as exc:
        client(fabric).run_table_maintenance("ws1", "lh1", "orders", "dbo")
    assert exc.value.code == MAINTENANCE_BUSY
    assert str(exc.value) == ("Table maintenance that KratosForge didn't start is running in this lakehouse in Fabric. "
                              "Fabric doesn't say which table it's on, so nothing was started on dbo.orders. "
                              "Try again once that run has finished.")
    assert fabric.starts() == []


@pytest.mark.parametrize("run", [
    {"id": "theirs", "jobType": "TableMaintenance", "status": "Completed"},
    {"id": "nb", "jobType": "RunNotebook", "status": "InProgress"},
    {"id": "nb", "status": "InProgress"},
])
def test_other_jobs_and_ended_runs_dont_stop_it(run):
    fabric = Fabric(others=[run])
    assert client(fabric).run_table_maintenance("ws1", "lh1", "orders") == "job-1"


@pytest.mark.parametrize("status", [401, 403, 404, 500])
def test_runs_that_cant_be_listed_start_nothing(status):
    fabric = Fabric(list_status=status)
    with pytest.raises(FabricError) as exc:
        client(fabric).run_table_maintenance("ws1", "lh1", "orders", "dbo")
    assert str(exc.value).startswith("Couldn't check whether table maintenance is already running on dbo.orders (")
    assert str(exc.value).endswith("), so nothing was started. Try again in a few minutes.")
    assert exc.value.status == status and fabric.starts() == []


def test_a_start_that_fabric_refuses_isnt_counted_as_running():
    class Refuses(Fabric):
        def request(self, method, url, **kwargs):
            if method == "POST":
                self.calls.append((method, url))
                return Resp(400, {"errorCode": "Bad", "message": "no"})
            return super().request(method, url, **kwargs)

    with pytest.raises(FabricError):
        client(Refuses()).run_table_maintenance("ws1", "lh1", "orders")
    assert fabric_api._MAINTENANCE_STARTED == {}


def test_two_starts_at_once_on_one_table_start_one_job():
    fabric = Fabric()
    c = client(fabric)
    go, results = threading.Barrier(2), []

    def start():
        go.wait()
        try:
            results.append(c.run_table_maintenance("ws1", "lh1", "orders"))
        except FabricError as exc:
            results.append(exc.code)

    threads = [threading.Thread(target=start) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["TableMaintenanceRunning", "job-1"]
    assert len(fabric.starts()) == 1


# ---- what the Maintain page says


class Store:
    lakehouse_ids = {"LH_Silver": "lh-silver"}

    def workspace_of(self, lakehouse):
        return "ws-dev"

    def uri(self, lakehouse, schema, table):
        return f"abfss://{lakehouse}/{schema}/{table}"

    def options(self):
        return {}


def test_maintain_says_a_busy_table_plainly_and_goes_on_to_the_next(monkeypatch):
    monkeypatch.setattr(maintenance, "set_retention", lambda *a, **k: None)
    monkeypatch.setattr(maintenance, "fabric_keep_days", lambda uri, days, options=None: (days, days))
    busy = "Table maintenance is already running on dbo.orders in Fabric, so nothing was started."

    def run_table_maintenance(ws, lh, table, schema, **kwargs):
        if table == "orders":
            raise FabricError(busy, MAINTENANCE_BUSY)
        return "job-2"

    m = SimpleNamespace(fabric_jobs=SimpleNamespace(run_table_maintenance=run_table_maintenance),
                        _maintenance_gate=lambda *a: None, _log_fabric_run=lambda r: r | {"status": "NotStarted"})
    rows = [{"lakehouse": "LH_Silver", "schema": "dbo", "table": t, "retention_days": 7} for t in ("orders", "lines")]
    out = CloudMixin._maintain(m, Store(), rows, "dev")
    assert out[0] == {"table": "dbo.orders", "status": "Failed", "busy": True, "message": busy}
    assert out[1]["status"] == "NotStarted" and out[1]["job_id"] == "job-2"
