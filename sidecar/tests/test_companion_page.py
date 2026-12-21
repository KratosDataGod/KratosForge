"""Settings > Mobile companion's engine calls (companion_service.py, MC-006): hidden and refused
without the developer flag; the switch starts and stops the listener; pairing from the page's QR
text through the person's Allow; remove ends a connected phone now; Disconnect all phones turns
phones off; Allow from phone lists notebook and pipeline schedules only. Real sockets on 127.0.0.1."""

from __future__ import annotations

import functools
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from fabric_desktop import companion_service as cs
from fabric_desktop.companion import listener as lst
from fabric_desktop.companion import noise, pairing
from fabric_desktop.companion.feed import RunFeed
from fabric_desktop.companion.netprofile import Address
from fabric_desktop.integrations.store import IntegrationStore

from tests.test_companion_service import Phone

SCHEDULES = [
    {"id": "s_nb", "label": "Refresh customer dims", "target": {"kind": "notebook", "name": "Refresh customer dims"}},
    {"id": "s_pl", "label": "Pipeline: Daily sales load", "target": {"kind": "pipeline", "name": "Daily sales load"}},
    {"id": "s_meta", "label": "Dev metadata: every table", "target": {"kind": "metadata", "env": "dev"}},
]


class Schedules:
    def listing(self) -> list[dict[str, Any]]:
        return SCHEDULES

    def get(self, schedule_id: str) -> dict[str, Any]:
        for s in SCHEDULES:
            if s["id"] == schedule_id:
                return s
        raise LookupError(schedule_id)


class Page(cs.CompanionMixin):
    def __init__(self, root: Path):
        self.root = root
        self.integration_store = IntegrationStore(root / "i.sqlite")
        self.pc_schedules = Schedules()
        self._companion_feed = RunFeed(self, sources={})  # nothing running


@pytest.fixture(autouse=True)
def quick(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ProgramData", str(tmp_path / "programdata"))
    monkeypatch.delenv(cs.RELAY, raising=False)
    monkeypatch.setattr(lst, "PER_IP", 1000)
    monkeypatch.setattr("fabric_desktop.companion.service.DECISION_POLL", 0.02)
    monkeypatch.setattr(cs.netprofile, "snapshot", lambda: [Address("127.0.0.1", "lo", "Private")])
    monkeypatch.setattr(cs, "Listener", functools.partial(lst.Listener, allow_loopback=True))


@pytest.fixture
def page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Page]:
    monkeypatch.setenv(cs.FLAG, "1")
    keys = (noise.KeyPair.generate(), b"\x01" * 32)
    monkeypatch.setattr(cs, "load_keys", lambda root: keys)
    p = Page(tmp_path)
    yield p
    p.companion_shutdown()


def _wait(check: Any, seconds: float = 5) -> Any:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if got := check():
            return got
        time.sleep(0.02)
    return check()


def test_hidden_and_refused_without_the_developer_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(cs.FLAG, raising=False)
    p = Page(tmp_path)
    assert p.companion_status() == {"available": False}
    for call in (lambda: p.companion_set_on(True), p.companion_pair, lambda: p.companion_remove("dv_x"),
                 p.companion_disconnect_all, lambda: p.companion_allow("s_nb", True)):
        with pytest.raises(PermissionError):
            call()
    monkeypatch.setenv(cs.FLAG, "true")  # only "1" turns it on
    assert p.companion_status() == {"available": False}


def test_no_keys_means_nothing_starts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(cs.FLAG, "1")
    monkeypatch.setattr(cs, "load_keys", lambda root: None)
    p = Page(tmp_path)
    status = p.companion_status()
    assert status["ready"] is False and "keys" in status["problem"] and status["on"] is False
    with pytest.raises(PermissionError):
        p.companion_set_on(True)


def test_off_at_start_and_pairing_needs_it_on(page: Page) -> None:
    status = page.companion_status()
    assert status["on"] is False and status["listening"] == [] and status["phones"] == []
    with pytest.raises(PermissionError, match="Turn on"):
        page.companion_pair()


def test_switch_starts_and_stops_the_listener(page: Page) -> None:
    on = page.companion_set_on(True)
    assert on["on"] is True and on["listening"] == ["127.0.0.1"] and on["port"]
    off = page.companion_set_on(False)
    assert off["on"] is False and off["listening"] == []
    assert page._companion_state()["listener"] is None


def test_pair_from_the_page_allow_then_remove_ends_the_connection(page: Page) -> None:
    status = page.companion_set_on(True)
    port = status["port"]
    req = page.companion_pair()
    assert set(req) == {"id", "qr", "expires_in"}
    assert pairing.parse_qr(req["qr"])["a"] == [f"127.0.0.1:{port}"]
    phone = Phone()
    c, code, session = phone.pair(port, req["qr"])
    waiting = _wait(lambda: page.companion_status()["waiting"])
    assert waiting[0]["code"] == code and waiting[0]["name"] == "Test phone"
    after = page.companion_decide(req["id"], True, "monitor")
    told = json.loads(session.decrypt(c.recv()))
    assert told["t"] == "paired" and told["grant"] == "monitor"
    phone.device_id = told["device_id"]
    [row] = after["phones"]
    assert row["id"] == phone.device_id and row["grant"] == "monitor" and row["platform"] == "ios"
    c2, s2 = phone.connect(port)
    got = phone.call(c2, s2, "companion_get_pc_status")
    assert got["ok"] is True, got
    assert _wait(lambda: page.companion_status()["phones"][0]["connected"])
    gone = page.companion_remove(phone.device_id)
    assert gone["phones"] == []
    assert c2.closed()
    with pytest.raises(ValueError):
        page.companion_remove(phone.device_id)


def test_deny_stores_nothing(page: Page) -> None:
    port = page.companion_set_on(True)["port"]
    req = page.companion_pair()
    Phone().pair(port, req["qr"])
    _wait(lambda: page.companion_status()["waiting"])
    assert page.companion_decide(req["id"], False)["phones"] == []
    with pytest.raises(ValueError):
        page.companion_decide(req["id"], True)  # answered already
    with pytest.raises(ValueError):
        page.companion_decide("pr_x", True, grant="everything")


def test_cancel_pair_burns_the_code(page: Page) -> None:
    port = page.companion_set_on(True)["port"]
    req = page.companion_pair()
    page.companion_cancel_pair(req["id"])
    with pytest.raises(ConnectionError):  # the PC closes without answering
        Phone().pair(port, req["qr"])


def test_disconnect_all_turns_phones_off_and_keeps_them_paired(page: Page) -> None:
    port = page.companion_set_on(True)["port"]
    req = page.companion_pair()
    phone = Phone()
    c, _, session = phone.pair(port, req["qr"])
    _wait(lambda: page.companion_status()["waiting"])
    page.companion_decide(req["id"], True, "monitor_and_run")
    phone.device_id = json.loads(session.decrypt(c.recv()))["device_id"]
    c2, s2 = phone.connect(port)
    got = phone.call(c2, s2, "companion_get_pc_status")
    assert got["ok"] is True, got
    status = page.companion_disconnect_all()
    assert status["on"] is False and status["listening"] == []
    assert [p["grant"] for p in status["phones"]] == ["monitor_and_run"]
    assert c2.closed()
    with pytest.raises(PermissionError):
        page.companion_pair()


def test_relay_address_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for raw, want in [("192.168.1.5:8765", ("192.168.1.5", 8765)), ("[fd00::5]:443", ("fd00::5", 443)),
                      ("", None), ("host", None), ("host:0", None), ("host:99999", None), (":80", None)]:
        monkeypatch.setenv(cs.RELAY, raw)
        assert cs.relay_address() == want, raw
    assert cs._address("fd00::5", 9) == "[fd00::5]:9" and cs._address("10.0.0.2", 9) == "10.0.0.2:9"


def test_allow_from_phone_lists_notebooks_and_pipelines_only(page: Page, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("fabric_desktop.companion.allowlist.fingerprint", lambda svc, s: "h-" + s["id"])
    rows = page.companion_status()["schedules"]
    assert [r["id"] for r in rows] == ["s_pl", "s_nb"]  # by label; metadata schedules aren't offered
    assert not any(r["allowed"] for r in rows)
    rows = page.companion_allow("s_nb", True)["schedules"]
    assert {r["id"]: (r["allowed"], r["state"]) for r in rows} == {"s_nb": (True, "ready"), "s_pl": (False, "")}
    with pytest.raises(ValueError, match="notebook and pipeline"):
        page.companion_allow("s_meta", True)
    rows = page.companion_allow("s_nb", False)["schedules"]
    assert not any(r["allowed"] for r in rows)
