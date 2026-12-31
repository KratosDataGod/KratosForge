"""Fabric pipeline runs for Monitor > Runs (Data Factory DF-1): job history and activity runs, reads only."""

import time

import pytest

from fabric_desktop import fabric_pipeline_runs_service as fpr
from fabric_desktop import schedule_service
from fabric_desktop.fabric_api import FabricClient
from fabric_desktop.service import Service

WS = "11111111-2222-3333-4444-555555555555"
JOB = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
TOKEN = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJl"


class FakeFabric:
    calls: list = []

    def __init__(self, token):
        pass

    def list_workspaces(self):
        return [{"id": "ws1", "displayName": "Sales Dev"}, {"id": "ws2", "displayName": "Other"}]

    def list_items(self, ws):
        return {"ws1": [{"id": "pl1", "type": "DataPipeline", "displayName": "pl_customer_load"},
                        {"id": "nb1", "type": "Notebook", "displayName": "Load"}],
                "ws2": [{"id": "pl2", "type": "DataPipeline", "displayName": "pl_other"}]}[ws]

    def list_job_instances(self, ws, item):
        FakeFabric.calls.append(("runs", item))
        if item == "pl2":
            return [{"id": "j3", "status": "Completed", "startTimeUtc": "2026-10-24T07:00:00", "endTimeUtc": "2026-10-24T07:01:00"}]
        return [{"id": "j2", "status": "Failed", "invokeType": "Scheduled", "startTimeUtc": "2026-10-24T06:00:00.1234567Z",
                 "endTimeUtc": "2026-10-24T06:04:12.1234567Z",
                 "failureReason": {"message": f"Login failed with Bearer {TOKEN}"}},
                {"id": "j1", "status": "InProgress", "startTimeUtc": "2026-10-23T06:00:00Z", "endTimeUtc": None}]


class Account:
    """A sign-in as Monitor sees it: who, in which organization, and a saved token (none signed out)."""

    def __init__(self, user=None, tenant="t1"):
        self.user, self.tenant = user, tenant if user else None

    def silent_token(self, scopes):
        return "tok" if self.user else None

    def signed_in_user(self):
        return self.user

    def signed_in_tenant(self):
        return self.tenant

    def fabric_token(self):
        raise AssertionError("an interactive sign-in was started")

    def sign_out(self):
        self.user = self.tenant = None


@pytest.fixture
def svc(tmp_path, monkeypatch):
    FakeFabric.calls = []
    for mod in (fpr, schedule_service):
        monkeypatch.setattr(mod, "FabricClient", FakeFabric)
    monkeypatch.setattr(Service, "auth", property(lambda self: Account("ana@contoso.com")))
    return Service(root=tmp_path / "app")


def _settled(svc, **kw):
    out = svc.fabric_pipeline_runs(**kw)
    for _ in range(200):
        if not out["pending"]:
            return out
        time.sleep(0.02)
        out = svc.fabric_pipeline_runs(**{k: v for k, v in kw.items() if k != "refresh"})
    raise AssertionError("scan never finished")


def test_runs_of_the_pinned_workspaces_pipelines_newest_first_with_secrets_removed(svc):
    svc.set_workspace_mark("ws1", "pins", True)
    out = _settled(svc)
    assert [r["job_id"] for r in out["runs"]] == ["j2", "j1"]  # only ws1, and only its pipeline
    failed, running = out["runs"]
    assert (failed["name"], failed["state"], failed["native_status"], failed["invoke"]) == (
        "pl_customer_load", "failed", "Failed", "Scheduled")
    assert failed["seconds"] == 252.0 and failed["workspace_name"] == "Sales Dev" and failed["where"] == "fabric"
    assert TOKEN not in failed["message"] and "[removed]" in failed["message"]
    assert running["state"] == "running" and running["seconds"] is None
    assert (out["workspaces"], out["pipelines"], out["missed"]) == (1, 1, 0)


def test_copy_job_and_dataflow_runs_are_listed_with_their_kind(svc, monkeypatch):
    items = [{"id": "pl2", "type": "DataPipeline", "displayName": "pl_other"},
             {"id": "cj1", "type": "CopyJob", "displayName": "cj_erp"},
             {"id": "df1", "type": "Dataflow", "displayName": "df_products"},
             {"id": "lh1", "type": "Lakehouse", "displayName": "LH"}]
    monkeypatch.setattr(FakeFabric, "list_items", lambda self, ws: items if ws == "ws2" else [])
    out = _settled(svc, workspace_ids=["ws2"])
    assert {(r["name"], r["kind"]) for r in out["runs"]} == {
        ("cj_erp", "copy job"), ("df_products", "dataflow"), ("pl_other", "pipeline")}
    assert (out["items"], out["pipelines"]) == (3, 1)
    assert ("runs", "lh1") not in FakeFabric.calls


def test_chosen_workspaces_and_all_workspaces(svc):
    assert [r["job_id"] for r in _settled(svc, workspace_ids=["ws2"])["runs"]] == ["j3"]
    assert [r["job_id"] for r in _settled(svc, all_workspaces=True)["runs"]] == ["j3", "j2", "j1"]


def test_the_scan_is_cached_until_refresh(svc):
    _settled(svc, all_workspaces=True)
    before = len(FakeFabric.calls)
    assert not svc.fabric_pipeline_runs(all_workspaces=True)["pending"]
    assert len(FakeFabric.calls) == before  # served from the cache
    _settled(svc, all_workspaces=True, refresh=True)
    assert len(FakeFabric.calls) == before + 2


def test_a_failed_pipeline_read_is_counted_not_raised(svc, monkeypatch):
    def broken(self, ws, item):
        raise RuntimeError("403")
    monkeypatch.setattr(FakeFabric, "list_job_instances", broken)
    out = _settled(svc, all_workspaces=True)
    assert out["runs"] == [] and out["missed"] == 2 and "error" not in out


ODD = [None, 1, "x", True, 1.5, [], {}, [1], {"a": 1}]
P = {"workspace_id": "ws1", "workspace_name": "Sales Dev", "id": "pl1", "type": "DataPipeline", "displayName": "pl"}


@pytest.mark.parametrize("odd", ODD)
def test_a_job_with_odd_fields_is_still_a_row(odd):
    row = fpr.run_row({"id": odd, "status": odd, "invokeType": odd, "startTimeUtc": odd, "endTimeUtc": odd,
                       "failureReason": odd}, P | {"displayName": odd})
    assert all(isinstance(row[k], str) for k in ("job_id", "native_status", "invoke", "message", "name"))
    assert row["state"] == "unknown" and row["started"] in (None, "x") and row["seconds"] is None
    assert fpr.run_row(odd, P)["state"] == "unknown"


@pytest.mark.parametrize("odd", ODD)
def test_an_activity_with_odd_fields_is_still_a_row(odd):
    row = fpr.activity_row({"activityName": odd, "activityType": odd, "status": odd, "error": odd, "input": odd,
                            "activityRunStart": odd, "durationInMs": odd, "retryAttempt": odd, "activityRunId": odd})
    assert all(isinstance(row[k], str) for k in ("name", "type", "native_status", "run_id", "iteration"))
    assert row["ms"] in (None, 1, 1.5) and row["retry"] in (None, 1, 1.5) and row["state"] == "unknown"
    assert fpr.activity_row(odd)["state"] == "unknown"


def test_a_history_that_cant_be_read_is_one_missed_read_and_the_scan_finishes(svc, monkeypatch):
    jobs = FakeFabric.list_job_instances
    monkeypatch.setattr(FakeFabric, "list_job_instances",
                        lambda self, ws, item: 5 if item == "pl2" else jobs(self, ws, item))  # not a list
    out = _settled(svc, all_workspaces=True)
    assert out["missed"] == 1 and [r["job_id"] for r in out["runs"]] == ["j2", "j1"] and "error" not in out


def test_a_token_that_cant_be_read_says_why(svc, monkeypatch):
    class NoClient(Account):
        def silent_token(self, scopes):
            raise RuntimeError("No client ID configured")
    monkeypatch.setattr(Service, "auth", property(lambda self: NoClient("ana@contoso.com")))
    out = svc.fabric_pipeline_runs()
    assert out["pending"] is False and "No client ID configured" in out["error"]


def test_signed_out_asks_to_sign_in_and_never_opens_a_sign_in(svc, monkeypatch):
    """CPC-006: Monitor opens with this. Signed out it answers at once with signed_out, keeps nothing (so
    the scan starts once signed in) and never asks for a token that could open a sign-in window."""
    asked = []

    class SignedOut(Account):
        def silent_token(self, scopes):
            asked.append(scopes)
            return None

        def fabric_token(self):
            raise AssertionError("an interactive sign-in was started")

    monkeypatch.setattr(Service, "auth", property(lambda self: SignedOut()))
    out = svc.fabric_pipeline_runs()
    assert out == {"pending": False, "runs": [], "scope": {"all_workspaces": False, "workspace_ids": []}, "signed_out": True}
    assert asked == [fpr.FABRIC_SCOPES] and FakeFabric.calls == []
    assert svc._fabric_pipeline_runs is None  # nothing kept: signed in, the next call scans
    monkeypatch.setattr(Service, "auth", property(lambda self: Account("ana@contoso.com")))
    assert _settled(svc, all_workspaces=True)["runs"]


def _signed_in_as(monkeypatch, account):
    monkeypatch.setattr(Service, "auth", property(lambda self: account))


def test_after_sign_out_the_earlier_scan_is_never_shown(svc, monkeypatch):
    """WR-1195: Monitor asks again without refresh; the runs read before Sign out aren't the answer."""
    ana = Account("ana@contoso.com")
    _signed_in_as(monkeypatch, ana)
    assert _settled(svc, all_workspaces=True)["runs"]
    svc.sign_out()
    assert svc._fabric_pipeline_runs is None
    assert svc.fabric_pipeline_runs(all_workspaces=True) == {"pending": False, "runs": [], "signed_out": True,
                                          "scope": {"all_workspaces": True, "workspace_ids": []}}


def test_signed_out_elsewhere_the_earlier_scan_is_never_shown(svc, monkeypatch):
    """Signed out without this engine's Sign out (another window, or the saved sign-in removed)."""
    _signed_in_as(monkeypatch, Account("ana@contoso.com"))
    assert _settled(svc, all_workspaces=True)["runs"]
    _signed_in_as(monkeypatch, Account())
    out = svc.fabric_pipeline_runs(all_workspaces=True)
    assert out["signed_out"] is True and out["runs"] == []
    assert svc._fabric_pipeline_runs is None


@pytest.mark.parametrize("other", [Account("ben@contoso.com"), Account("ana@contoso.com", tenant="t2")],
                         ids=["another account", "another organization"])
def test_another_account_or_organization_starts_its_own_scan(svc, monkeypatch, other):
    _signed_in_as(monkeypatch, Account("ana@contoso.com"))
    assert _settled(svc, all_workspaces=True)["runs"]
    FakeFabric.calls = []
    _signed_in_as(monkeypatch, other)
    first = svc.fabric_pipeline_runs(all_workspaces=True)
    assert first["pending"] is True and first["runs"] == []  # not the earlier account's list
    assert "account" not in first and _settled(svc, all_workspaces=True)["runs"] and FakeFabric.calls


def test_a_scan_that_ends_after_sign_out_or_a_switch_is_not_kept(svc, monkeypatch):
    scope = {"all_workspaces": False, "workspace_ids": []}
    ana, ben = ["ana@contoso.com", "t1"], ["ben@contoso.com", "t1"]
    done = {"pending": False, "runs": [{"job_id": "j9"}], "scope": scope, "account": ana}
    svc._fabric_pipeline_runs = None  # signed out while ana's scan ran
    svc._set_pipeline_runs(done)
    _signed_in_as(monkeypatch, Account())
    assert svc.fabric_pipeline_runs()["signed_out"] is True and svc._fabric_pipeline_runs is None
    svc._set_pipeline_runs(done)
    _signed_in_as(monkeypatch, Account("ben@contoso.com"))
    with monkeypatch.context() as m:  # ben's scan starts instead of showing ana's
        m.setattr(fpr.threading, "Thread", lambda **kw: type("T", (), {"start": lambda self: None})())
        assert svc.fabric_pipeline_runs() == {"pending": True, "runs": [], "scope": scope}
    svc._fabric_pipeline_runs = {"pending": True, "runs": [], "scope": scope, "account": ben}  # ben's scan started
    svc._set_pipeline_runs(done)
    assert svc._fabric_pipeline_runs["account"] == ben and svc._fabric_pipeline_runs["pending"] is True
    svc._set_pipeline_runs({**done, "account": ben})
    assert svc._fabric_pipeline_runs["runs"] == [{"job_id": "j9"}]


class FakeSession:
    def __init__(self, reply):
        self.reply, self.sent = reply, []

    def request(self, method, url, **kw):
        self.sent.append((method, url, kw))
        reply = self.reply

        class R:
            status_code = 200
            ok = True
            headers: dict = {}

            def json(self):
                return reply
        return R()


ACTIVITIES = [
    {"pipelineRunId": "j2", "activityName": "Copy customers", "activityType": "Copy", "activityRunId": "a2",
     "status": "Failed", "activityRunStart": "2026-10-24T06:00:14Z", "activityRunEnd": "2026-10-24T06:03:55Z",
     "durationInMs": 221000, "input": {"source": {"connectionString": "Server=x;Password=hunter2", "sas": "?sig=abc123"}},
     "output": {"rowsRead": 0}, "retryAttempt": None,
     "error": {"errorCode": "SqlFailedToConnect", "message": "Cannot connect", "failureType": "UserError"}},
    {"pipelineRunId": "j2", "activityName": "Get watermark", "activityType": "Lookup", "activityRunId": "a1",
     "status": "Succeeded", "activityRunStart": "2026-10-24T06:00:00Z", "activityRunEnd": "2026-10-24T06:00:14Z",
     "durationInMs": 14000, "input": {}, "output": {"firstRow": {"wm": "x" * 20000}},
     "error": {"errorCode": "", "message": "", "failureType": "", "target": "Get watermark"}},
]


def test_activity_runs_query_one_run_with_a_window_around_it():
    session = FakeSession(ACTIVITIES)
    client = FabricClient(lambda: "tok", session=session)
    out = client.query_activity_runs("ws1", "j2", "2026-10-24T05:55:00.000Z", "2026-10-24T06:09:12.000Z")
    [(method, url, kw)] = session.sent
    assert method == "POST" and url.endswith("/workspaces/ws1/datapipelines/pipelineruns/j2/queryactivityruns")
    assert kw["json"]["lastUpdatedAfter"] == "2026-10-24T05:55:00.000Z" and kw["json"]["filters"] == []
    assert len(out) == 2


def test_activity_rows_are_shaped_capped_and_redacted(svc, monkeypatch):
    seen = {}

    class Client:
        def query_activity_runs(self, ws, job, after, before):
            seen.update(ws=ws, job=job, after=after, before=before)
            return ACTIVITIES
    monkeypatch.setattr(Service, "fabric", property(lambda self: Client()))
    out = svc.fabric_pipeline_activity_runs(WS, JOB, "2026-10-24T06:00:00.1234567Z", "2026-10-24T06:04:12Z")
    assert seen == {"ws": WS, "job": JOB, "after": "2026-10-24T05:55:00.123Z", "before": "2026-10-24T06:09:12.000Z"}
    copy, lookup = out["activities"]
    assert (copy["name"], copy["type"], copy["state"], copy["ms"]) == ("Copy customers", "Copy", "failed", 221000)
    assert copy["error"] == {"code": "SqlFailedToConnect", "message": "Cannot connect", "failure_type": "UserError"}
    assert "abc123" not in copy["input"]["text"]
    assert lookup["state"] == "succeeded" and lookup["error"] is None and lookup["input"]["text"] == ""
    assert lookup["output"]["truncated"] and len(lookup["output"]["text"]) == fpr.TEXT_LIMIT


def test_activity_runs_need_a_run_with_guids(svc):
    for ws, job in ((WS, ""), ("", JOB), ("../ws", JOB), (WS, "j2/../../items"), (WS + "\n", JOB)):
        with pytest.raises(ValueError):
            svc.fabric_pipeline_activity_runs(ws, job)


def test_times_keep_their_offset_and_seven_digit_fractions():
    assert fpr._parse("2026-10-24T11:00:00.1234567+05:00") == fpr._parse("2026-10-24T06:00:00.123456Z")
    assert fpr._seconds("2026-10-24T06:00:00Z", "2026-10-24T06:00:01.5Z") == 1.5
    assert fpr._parse("not a time") is None and fpr._parse(None) is None


def test_both_calls_are_read_only_and_not_quick():
    from fabric_desktop import audit, server
    for name in ("fabric_pipeline_runs", "fabric_pipeline_activity_runs"):
        assert name in server.METHODS and name in audit.READ_ONLY and name not in server.QUICK
