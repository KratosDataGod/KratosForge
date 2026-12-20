"""WR-664: no table maintenance job starts in Fabric while another may be on the same table, since two
OPTIMIZE or VACUUM runs at once rewrite the same files. Fabric's list of a lakehouse's job runs doesn't say
which table a run is on, so a run this app started is matched by its own record, and a run started elsewhere
(another PC, a schedule, Fabric's own page) stops it. No request reaches Fabric: every answer is a fake."""

from __future__ import annotations

import importlib
import threading
from types import SimpleNamespace

import pytest

import datetime as dt
import json
import logging

from fabric_desktop import app_settings, cloud_service, fabric_api, fabric_compute, maintenance, maintenance_jobs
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
    assert str(exc.value) == ("Table maintenance that wasn't started from KratosForge on this PC is running in this "
                              "lakehouse in Fabric. Fabric doesn't say which table it's on, so nothing was started on "
                              "dbo.orders. Try again once that run has finished.")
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
    assert out[0] == {"table": "dbo.orders", "status": "Skipped", "busy": True, "message": busy}
    assert out[1]["status"] == "NotStarted" and out[1]["job_id"] == "job-2"


# ---- WR-676: its own jobs, whichever process or session started them


def test_after_a_restart_its_own_running_job_is_still_its_own(monkeypatch):
    fabric = Fabric()
    client(fabric).run_table_maintenance("ws1", "lh1", "orders", "dbo")
    monkeypatch.setattr(fabric_api, "_MAINTENANCE_STARTED", {})  # the app started again
    c = client(fabric)
    assert c.run_table_maintenance("ws1", "lh1", "lines", "dbo") == "job-2"  # another table: starts
    with pytest.raises(FabricError, match="already running on dbo.orders"):  # its own table: said as such
        c.run_table_maintenance("ws1", "lh1", "orders", "dbo")


def test_a_job_another_process_on_this_pc_started_is_known():
    fabric = Fabric(others=[{"id": "agent-job", "jobType": "TableMaintenance", "status": "InProgress"}])
    maintenance_jobs.remember({"agent-job": maintenance_jobs.key("LH1", None, "Orders")})  # a scheduled run, say
    with pytest.raises(FabricError, match="already running on dbo.orders"):
        client(fabric).run_table_maintenance("ws1", "lh1", "orders", "dbo")
    assert client(fabric).run_table_maintenance("ws1", "lh1", "lines") == "job-1"


RUN = {"request_id": "r1", "status": "Completed", "workspace_id": "ws1", "meta_lakehouse_id": "meta",
       "started_at": "2026-12-07T10:00:00+00:00", "finished_at": "2026-12-07T10:30:00Z"}


def _job(job_id="fabric-orders", lakehouse="lh1", table="orders", schema="dbo", workspace="ws1"):
    return {"id": job_id, "workspace_id": workspace, "lakehouse_id": lakehouse, "schema": schema, "table": table}


def _instance(job_id="fabric-orders", item="lh1", kind="TableMaintenance", start="2026-12-07T10:29:00Z"):
    return {"id": job_id, "itemId": item, "jobType": kind, "status": "InProgress", "startTimeUtc": start}


def _read(monkeypatch, results, instances, run=RUN):
    """meta_fabric_result for a run whose results file holds ``results``, with Fabric answering each job
    instance from ``instances`` (job id: its instance, or an exception). Returns the instances asked for."""
    asked = []

    class Files:
        def __init__(self, token):
            pass

        def read_bytes(self, ws, lh, path):
            return json.dumps({"results": results}).encode()

    def job_instance(ws, item, job_id):
        asked.append((ws, item, job_id))
        found = instances[job_id]
        if isinstance(found, Exception):
            raise found
        return found

    monkeypatch.setattr(cloud_service, "FileStore", Files)
    svc = SimpleNamespace(fabric_runs=lambda n: [run], auth=SimpleNamespace(storage_token=lambda: "t"),
                          fabric=SimpleNamespace(job_instance=job_instance))
    svc._remember_run_maintenance = lambda *a: CloudMixin._remember_run_maintenance(svc, *a)
    assert CloudMixin.meta_fabric_result(svc, run["request_id"])["results"] == results
    return asked


def test_a_job_a_fabric_run_queued_is_known_once_fabric_confirms_it(monkeypatch):
    """Optimize after a run in Fabric: the runner says which job it started on which table, and reading the
    results records it once Fabric confirms it, so the app's own Optimize isn't refused for it (META-12)."""

    class Runner:  # the runner's client, in Fabric
        def __init__(self, token):
            pass

        def run_table_maintenance(self, ws, lh, table, schema=None, **kw):
            return f"fabric-{table}"

    monkeypatch.setattr(fabric_api, "FabricClient", Runner)
    monkeypatch.setattr(maintenance, "fabric_keep_days", lambda uri, days, options=None: (days, days))
    project = SimpleNamespace(entities={"orders": SimpleNamespace(layer="silver", schema="dbo", table="orders")},
                              layer=lambda name: SimpleNamespace(lakehouse="LH_Silver", retention_days=7))
    results = [{"entity": "orders", "status": "ok", "rows_written": 3}]
    fabric_compute._optimize(project, {"lakehouse_ids": {"LH_Silver": "lh1"}, "workspace_id": "ws1"}, results,
                             lambda: "t", SimpleNamespace(uri=lambda *a: "abfss://x", options=lambda: {}))
    assert results[0]["maintenance_job"] == _job()
    monkeypatch.setattr(fabric_api, "FabricClient", FabricClient)  # back on this PC
    assert not maintenance_jobs.path().exists()  # nothing known yet
    fabric = Fabric(others=[{"id": "fabric-orders", "jobType": "TableMaintenance", "status": "InProgress"}])
    with pytest.raises(FabricError, match="wasn't started from KratosForge"):
        client(fabric).run_table_maintenance("ws1", "lh1", "lines", "dbo")
    assert _read(monkeypatch, results, {"fabric-orders": _instance()}) == [("ws1", "lh1", "fabric-orders")]
    assert client(fabric).run_table_maintenance("ws1", "lh1", "lines", "dbo") == "job-1"  # its own, on another table
    with pytest.raises(FabricError, match="already running on dbo.orders"):
        client(fabric).run_table_maintenance("ws1", "lh1", "orders", "dbo")


@pytest.mark.parametrize("instance", [
    _instance(start="2026-12-07T09:59:59Z"),  # started before the run did: someone else's
    _instance(start="2026-12-07T10:30:01Z"),  # after the run ended
    _instance(start=None),
    _instance(kind="RunNotebook"),
    _instance(item="lh-other"),  # on another lakehouse
    _instance(job_id="another-id"),
    OSError("404 not found"),  # Fabric doesn't know it
    "not a job",
], ids=["before", "after", "no start", "notebook", "other lakehouse", "other id", "unknown", "not a dict"])
def test_a_forged_results_file_records_nothing_fabric_doesnt_confirm(monkeypatch, caplog, instance):
    """Anyone who can write the meta lakehouse's Files can write a results file: a job named there that Fabric
    doesn't show as table maintenance on that lakehouse, started while this run ran, isn't recorded, so it
    still stops a start as a job nobody recorded."""
    with caplog.at_level(logging.INFO, logger="fabric_desktop.cloud_service"):
        _read(monkeypatch, [{"entity": "orders", "maintenance_job": _job()}], {"fabric-orders": instance})
    assert maintenance_jobs.known() == {}
    assert "Not recording table maintenance job fabric-orders" in caplog.text
    fabric = Fabric(others=[{"id": "fabric-orders", "jobType": "TableMaintenance", "status": "InProgress"}])
    with pytest.raises(FabricError, match="wasn't started from KratosForge"):
        client(fabric).run_table_maintenance("ws1", "lh1", "lines", "dbo")


def test_a_job_in_another_workspace_than_the_runs_isnt_even_looked_up(monkeypatch, caplog):
    with caplog.at_level(logging.INFO, logger="fabric_desktop.cloud_service"):
        asked = _read(monkeypatch, [{"entity": "orders", "maintenance_job": _job(workspace="ws-other")}],
                      {"fabric-orders": _instance()})
    assert asked == [] and maintenance_jobs.known() == {}
    assert "names another workspace than run r1's" in caplog.text


def test_a_job_named_twice_or_past_one_per_result_isnt_recorded(monkeypatch):
    twice = [{"entity": "a", "maintenance_job": _job()}, {"entity": "b", "maintenance_job": _job(table="b")}]
    assert _read(monkeypatch, twice, {"fabric-orders": _instance()}) == []
    assert maintenance_jobs.known() == {}
    many = [{"entity": "a", "maintenance_job": [_job("j1"), _job("j2")]}]  # one result can't hold several
    assert _read(monkeypatch, many, {}) == []


def test_a_run_whose_end_isnt_known_records_nothing(monkeypatch):
    run = RUN | {"finished_at": None}
    assert _read(monkeypatch, [{"entity": "orders", "maintenance_job": _job()}], {}, run=run) == []
    assert maintenance_jobs.known() == {}


def test_results_without_a_whole_job_claim_nothing():
    assert maintenance_jobs.claimed([{"entity": "a"}, {"maintenance_job": {"id": "j1", "table": "t"}},
                                     {"maintenance_job": "j2"}, "x",
                                     {"maintenance_job": _job() | {"schema": 3}},
                                     {"maintenance_job": _job() | {"lakehouse_id": ""}}]) == []


def test_a_damaged_record_counts_as_empty_so_an_unknown_job_still_stops_it():
    where = maintenance_jobs.path()
    where.parent.mkdir(parents=True, exist_ok=True)
    where.write_text("{not json", encoding="utf-8")
    fabric = Fabric(others=[{"id": "x", "jobType": "TableMaintenance", "status": "InProgress"}])
    with pytest.raises(FabricError, match="wasn't started from KratosForge"):
        client(fabric).run_table_maintenance("ws1", "lh1", "orders")
    assert fabric.starts() == []


def test_a_record_that_cant_be_written_doesnt_stop_a_start(caplog):
    where = maintenance_jobs.path()
    where.mkdir(parents=True)  # a folder where the file should be
    with caplog.at_level(logging.WARNING, logger="fabric_desktop.maintenance_jobs"):
        assert client(Fabric()).run_table_maintenance("ws1", "lh1", "orders") == "job-1"
    assert "Couldn't record table maintenance job(s) job-1" in caplog.text


def test_entries_older_than_the_keep_days_are_dropped():
    then = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    maintenance_jobs.remember({"old": maintenance_jobs.key("lh", None, "a")}, now=then)
    maintenance_jobs.remember({"kept": maintenance_jobs.key("lh", None, "b")},
                              now=then + dt.timedelta(days=maintenance_jobs.KEEP_DAYS - 1))
    maintenance_jobs.remember({"new": maintenance_jobs.key("lh", None, "c")},
                              now=then + dt.timedelta(days=maintenance_jobs.KEEP_DAYS, hours=1))
    assert sorted(maintenance_jobs.known()) == ["kept", "new"]


def test_the_record_is_in_the_apps_data_folder(monkeypatch, tmp_path):
    from fabric_desktop import service
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    fresh = importlib.reload(maintenance_jobs)  # this test's own path(), not the one every test is given
    assert fresh.path() == service.data_dir() / "table_maintenance_jobs.json"


def test_a_finished_job_is_no_longer_kept_by_this_process():
    """WR-955: a job this process started is forgotten once its lakehouse's runs show it finished, so the
    process's own list doesn't grow for as long as the app runs; a job in another lakehouse is kept."""
    fabric = Fabric()
    c = client(fabric)
    fabric_api._MAINTENANCE_STARTED["elsewhere"] = maintenance_jobs.key("lh2", "dbo", "orders")
    assert c.run_table_maintenance("ws1", "lh1", "orders", "dbo") == "job-1"
    fabric.runs[0]["status"] = "Completed"
    assert c.run_table_maintenance("ws1", "lh1", "orders", "dbo") == "job-2"
    assert set(fabric_api._MAINTENANCE_STARTED) == {"elsewhere", "job-2"}


def test_a_job_forgotten_while_fabric_still_runs_it_still_stops_a_start(monkeypatch):
    """Fabric's list missed it once, so it was forgotten here; listed again as running, it stops a start."""
    monkeypatch.setattr(maintenance_jobs, "known", lambda: {})
    fabric = Fabric()
    c = client(fabric)
    c.run_table_maintenance("ws1", "lh1", "orders", "dbo")
    hidden = fabric.runs.pop()
    c.run_table_maintenance("ws1", "lh1", "customers", "dbo")
    assert "job-1" not in fabric_api._MAINTENANCE_STARTED
    fabric.runs.insert(0, hidden)
    with pytest.raises(FabricError, match="wasn't started from KratosForge on this PC") as exc:
        c.run_table_maintenance("ws1", "lh1", "orders", "dbo")
    assert exc.value.code == MAINTENANCE_BUSY
