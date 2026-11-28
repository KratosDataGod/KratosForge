"""A paired phone's calls (MC-005, first part): the companion registry's capabilities and the
channel that checks the operational-key signature and runs each command once."""

from __future__ import annotations

import base64
import json
import threading
import time
from typing import Any

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from fabric_desktop.companion import capabilities as caps
from fabric_desktop.companion import channel as ch
from fabric_desktop.companion.feed import RunFeed, run
from fabric_desktop.integrations.audit import IntegrationAudit
from fabric_desktop.integrations.store import IntegrationStore

HH = b"h" * 32


@pytest.fixture(autouse=True)
def no_policy(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ProgramData", str(tmp_path / "programdata"))


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


class FakeService:
    def __init__(self) -> None:
        self.state = {"sql": "running", "notebooks": "running", "pipeline": "running", "fabric": "running"}
        self.cancelled: list[tuple[str, str]] = []
        self.slow = 0.0
        self._companion_feed = RunFeed(self, sources={
            "sql_runs": lambda s, now: [run("sql", "ex_1", "SQL query", s.state["sql"], can_cancel=True,
                                            message='Binder Error: column "secret_value_42" not found', now=now)],
            "notebook_batches": lambda s, now: [run("notebooks", "b1", "Notebooks: a", s.state["notebooks"],
                                                    can_cancel=True, now=now)],
            "pipelines": lambda s, now: [run("pipeline", "p1", "Pipeline: x", s.state["pipeline"], can_cancel=True, now=now)],
            "fabric_jobs": lambda s, now: [run("fabric", "w/i/j", "Fabric job", s.state["fabric"], can_cancel=True, now=now)],
        })

    def _stop(self, kind: str, native: str) -> dict[str, Any]:
        time.sleep(self.slow)
        self.cancelled.append((kind, native))
        self.state[kind] = "cancelled"
        return {}

    def sql_cancel(self, native: str) -> dict[str, Any]:
        return self._stop("sql", native)

    def notebook_batch_stop(self, native: str) -> dict[str, Any]:
        return self._stop("notebooks", native)

    def pipeline_run_cancel(self, native: str) -> dict[str, Any]:
        return self._stop("pipeline", native)


class Phone:
    def __init__(self, store: IntegrationStore, grants: tuple[str, ...] = ("READ_METADATA", "RUN_SAVED_ITEMS")):
        self.key = ec.generate_private_key(ec.SECP256R1())
        public = self.key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.client = store.add_companion("Phone", {"monitor": b64(public), "operational": b64(public)}, list(grants),
                                          time.time() + 86400)

    def sign(self, request_id: str, call: str, target: str, hh: bytes = HH, preset: str = "") -> str:
        return b64(self.key.sign(ch.statement(hh, request_id, call, target, preset), ec.ECDSA(hashes.SHA256())))


@pytest.fixture
def store(tmp_path: Any) -> IntegrationStore:
    return IntegrationStore(tmp_path / "integrations.sqlite")


@pytest.fixture
def svc() -> FakeService:
    return FakeService()


@pytest.fixture
def audit(store: IntegrationStore, tmp_path: Any) -> IntegrationAudit:
    return IntegrationAudit(store, tmp_path / "audit")


def channel(store: IntegrationStore, svc: FakeService, audit: IntegrationAudit, phone: Phone,
            commands: ch.Commands | None = None, on: bool = True, path: str = "companion-lan") -> ch.CompanionChannel:
    reg = caps.companion_registry(store, lambda: on, audit.record)
    return ch.CompanionChannel(reg, svc, phone.client, HH, path, commands or ch.Commands())


def send(c: ch.CompanionChannel, **request: Any) -> dict[str, Any]:
    return json.loads(c.handle(json.dumps(request).encode()))


def cancel(c: ch.CompanionChannel, phone: Phone, run_id: str, request_id: str = "req-00000001", **kw: Any) -> dict[str, Any]:
    sig = kw.pop("sig", None) or phone.sign(request_id, "companion_cancel_run", run_id, **kw)
    return send(c, n=1, call="companion_cancel_run", args={"id": run_id}, request_id=request_id, sig=sig)


def test_reads(store: IntegrationStore, svc: FakeService, audit: IntegrationAudit) -> None:
    c = channel(store, svc, audit, Phone(store))
    status = send(c, n=1, call="companion_get_pc_status")
    assert status["n"] == 1 and status["ok"] and status["result"]["active_runs"] == 4
    listed = send(c, call="companion_list_runs", args={"limit": 10})["result"]
    assert {r["id"] for r in listed["runs"]} == {"sql:ex_1", "notebooks:b1", "pipeline:p1", "fabric:w/i/j"}
    again = send(c, call="companion_watch", args={"since": listed["version"], "epoch": listed["epoch"]})["result"]
    assert again["reset"] is False and again["runs"] == []
    one = send(c, call="companion_get_run", args={"id": "sql:ex_1"})["result"]
    assert one["state"] == "running"
    assert send(c, call="companion_get_run", args={"id": "sql:nope"})["error"]["code"] == "not_found"


def test_a_failed_sql_message_keeps_only_its_first_clause(store: IntegrationStore, svc: FakeService,
                                                          audit: IntegrationAudit) -> None:
    c = channel(store, svc, audit, Phone(store))
    row = send(c, call="companion_get_run", args={"id": "sql:ex_1"})["result"]
    assert row["message"] == "Binder Error"
    assert "secret_value_42" not in json.dumps(send(c, call="companion_list_runs")["result"])


def test_a_signed_cancel_cancels_once(store: IntegrationStore, svc: FakeService, audit: IntegrationAudit) -> None:
    phone = Phone(store)
    c = channel(store, svc, audit, phone)
    first = cancel(c, phone, "sql:ex_1")
    assert first["ok"] and first["result"]["state"] == "cancelled"
    assert cancel(c, phone, "sql:ex_1") == first  # the same request id: the same answer, no second cancel
    assert svc.cancelled == [("sql", "ex_1")]


def test_the_same_command_at_once_runs_once(store: IntegrationStore, svc: FakeService, audit: IntegrationAudit) -> None:
    phone, commands = Phone(store), ch.Commands()
    svc.slow = 0.3
    answers: list[dict[str, Any]] = []
    sig = phone.sign("req-00000002", "companion_cancel_run", "notebooks:b1")

    def go() -> None:
        c = channel(store, svc, audit, phone, commands)  # two connections of the same phone
        answers.append(cancel(c, phone, "notebooks:b1", "req-00000002", sig=sig))

    threads = [threading.Thread(target=go) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert svc.cancelled == [("notebooks", "b1")]
    assert len(answers) == 4 and all(a == answers[0] for a in answers)


@pytest.mark.parametrize("bad", ["missing", "garbage", "other_session", "other_run", "other_call", "other_preset", "other_key"])
def test_a_command_not_signed_for_exactly_this_is_refused(bad: str, store: IntegrationStore, svc: FakeService,
                                                          audit: IntegrationAudit) -> None:
    phone = Phone(store)
    c = channel(store, svc, audit, phone)
    rid = "req-00000003"
    sig = {"missing": None, "garbage": "AAAA",
           "other_session": phone.sign(rid, "companion_cancel_run", "sql:ex_1", hh=b"x" * 32),
           "other_run": phone.sign(rid, "companion_cancel_run", "pipeline:p1"),
           "other_call": phone.sign(rid, "companion_get_run", "sql:ex_1"),
           "other_preset": phone.sign(rid, "companion_cancel_run", "sql:ex_1", preset="p"),
           "other_key": Phone(store).sign(rid, "companion_cancel_run", "sql:ex_1")}[bad]
    request: dict[str, Any] = {"n": 1, "call": "companion_cancel_run", "args": {"id": "sql:ex_1"}, "request_id": rid}
    if sig is not None:
        request["sig"] = sig
    out = send(c, **request)
    assert out["ok"] is False and out["error"]["code"] == "permission_denied"
    assert svc.cancelled == []
    line = audit.recent(5, phone.client["id"])[0]
    assert line["capability"] == "companion_cancel_run" and line["outcome"] == "permission_denied"


@pytest.mark.parametrize("rid", [None, "", "short", "x" * 65, "has space!", 5])
def test_a_command_needs_a_good_request_id(rid: Any, store: IntegrationStore, svc: FakeService,
                                           audit: IntegrationAudit) -> None:
    phone = Phone(store)
    c = channel(store, svc, audit, phone)
    out = send(c, call="companion_cancel_run", args={"id": "sql:ex_1"}, request_id=rid, sig="AAAA")
    assert out["error"]["code"] == "invalid_input" and svc.cancelled == []


def test_a_fabric_job_is_never_cancelled_from_the_phone(store: IntegrationStore, svc: FakeService,
                                                         audit: IntegrationAudit) -> None:
    phone = Phone(store)
    c = channel(store, svc, audit, phone)
    assert send(c, call="companion_get_run", args={"id": "fabric:w/i/j"})["result"]["can_cancel"] is False
    out = cancel(c, phone, "fabric:w/i/j")
    assert out["error"]["code"] == "unavailable" and svc.cancelled == []


def test_a_finished_run_cant_be_cancelled_and_a_refused_command_can_be_retried(
        store: IntegrationStore, svc: FakeService, audit: IntegrationAudit) -> None:
    phone = Phone(store)
    c = channel(store, svc, audit, phone)
    svc.state["pipeline"] = "succeeded"
    assert cancel(c, phone, "pipeline:p1", "req-00000004")["error"]["code"] == "unavailable"
    svc.state["pipeline"] = "running"
    assert cancel(c, phone, "pipeline:p1", "req-00000004")["ok"]  # not remembered: it never ran


def test_a_monitor_only_phone_can_read_but_not_cancel(store: IntegrationStore, svc: FakeService,
                                                      audit: IntegrationAudit) -> None:
    phone = Phone(store, grants=("READ_METADATA",))
    c = channel(store, svc, audit, phone)
    assert send(c, call="companion_list_runs")["ok"]
    assert cancel(c, phone, "sql:ex_1")["error"]["code"] == "permission_denied" and svc.cancelled == []


def test_the_phone_switch_off_refuses_everything(store: IntegrationStore, svc: FakeService, audit: IntegrationAudit) -> None:
    phone = Phone(store)
    c = channel(store, svc, audit, phone, on=False)
    assert send(c, call="companion_list_runs")["error"]["code"] == "integrations_disabled"
    assert cancel(c, phone, "sql:ex_1")["error"]["code"] == "integrations_disabled"


def test_a_command_never_runs_when_its_audit_line_cant_be_written(store: IntegrationStore, svc: FakeService) -> None:
    phone = Phone(store)

    def full_disk(*a: Any, **kw: Any) -> None:
        raise OSError("disk full")

    reg = caps.companion_registry(store, lambda: True, full_disk)
    c = ch.CompanionChannel(reg, svc, phone.client, HH, "companion-lan", ch.Commands())
    assert cancel(c, phone, "sql:ex_1")["error"]["code"] == "internal" and svc.cancelled == []
    assert send(c, call="companion_list_runs")["ok"]  # reading still answers


def test_ai_tool_capabilities_dont_exist_here(store: IntegrationStore, svc: FakeService, audit: IntegrationAudit) -> None:
    c = channel(store, svc, audit, Phone(store))
    for name in ("fabric_desktop_list_capabilities", "fabric_desktop_run_python", "__class__", "../x"):
        assert send(c, call=name)["error"]["code"] == "not_found"


@pytest.mark.parametrize("raw", [b"", b"not json", b"[]", b'"x"', b'{"call": 5}', b'{"call": "x", "args": []}',
                                 b"\xff\xfe", b"{" + b" " * ch.MAX_REQUEST + b"}"])
def test_anything_unexpected_is_invalid(raw: bytes, store: IntegrationStore, svc: FakeService,
                                        audit: IntegrationAudit) -> None:
    c = channel(store, svc, audit, Phone(store))
    out = json.loads(c.handle(raw))
    assert out["ok"] is False and out["error"]["code"] == "invalid_input"


def test_audit_lines_say_which_path(store: IntegrationStore, svc: FakeService, audit: IntegrationAudit) -> None:
    phone = Phone(store)
    send(channel(store, svc, audit, phone, path="companion-relay"), call="companion_list_runs")
    cancel(channel(store, svc, audit, phone), phone, "sql:ex_1")
    lines = [(r["channel"], r["capability"], r["outcome"]) for r in audit.recent(10, phone.client["id"])]
    assert ("companion-relay", "companion_list_runs", "ok") in lines
    assert ("companion-lan", "companion_cancel_run", "ok") in lines


def test_only_companion_channels() -> None:
    with pytest.raises(ValueError):
        ch.CompanionChannel(None, None, {"id": "x"}, HH, "mcp-stdio", ch.Commands())  # type: ignore[arg-type]


def test_remembered_answers_are_forgotten_after_a_while() -> None:
    now = [0.0]
    commands = ch.Commands(clock=lambda: now[0])
    runs: list[int] = []

    def go() -> dict[str, Any]:
        runs.append(1)
        return {"ok": True, "result": len(runs)}

    assert commands.once(("p", "r"), go) == commands.once(("p", "r"), go)
    now[0] = ch.REMEMBER_SECONDS + 1
    assert commands.once(("p", "r"), go)["result"] == 2
