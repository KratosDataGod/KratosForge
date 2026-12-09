"""Mutation kill tests for companion_service.py (batch 648): the page's calls refuse in their own words, the
relay link is made with the relay's address and named in the pairing code, stopping drops the phones, and the
engine's shutdown stops only what was started. The relay link is a stand-in here: nothing leaves this PC."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from fabric_desktop import companion_service as cs
from fabric_desktop.companion import pairing
from fabric_desktop.companion import relay_link as rl
from fabric_desktop.companion.allowlist import NotAllowed

from tests.test_companion_page import Page, page, quick  # noqa: F401 - the page tests' fixtures


class FakeLink:
    """Stands in for RelayLink: records how it was made, and never connects."""

    made: list[FakeLink] = []

    def __init__(self, handler: Any, relay_key: bytes, host: str, port: int, phones: Any, enabled: Any = None):
        self.args = (handler, relay_key, host, port, phones, enabled)
        self.host, self.port = host, port
        self.routing_id = "rt0123"
        self.connected = False
        self.started = self.stopped = False
        FakeLink.made.append(self)

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True


class FakeService:
    def __init__(self, phones: list[dict[str, Any]] | None = None, pair_error: str = ""):
        self._phones = phones or []
        self.pair_error = pair_error
        self.dropped: list[Any] = []
        self.pairings = SimpleNamespace(waiting=lambda: [], cancel=lambda rid: None)

    def phones(self) -> list[dict[str, Any]]:
        return self._phones

    def drop(self, device_id: Any = None) -> None:
        self.dropped.append(device_id)

    def connected(self) -> set[str]:
        return set()

    def pair(self, addresses: list[str]) -> dict[str, Any]:
        raise pairing.PairingError("full", self.pair_error)


@pytest.fixture
def link(monkeypatch: pytest.MonkeyPatch) -> type[FakeLink]:
    FakeLink.made = []
    monkeypatch.setattr(rl, "RelayLink", FakeLink)
    monkeypatch.setenv(cs.RELAY, "10.0.0.9:8765")
    return FakeLink


def test_without_the_flag_the_service_refuses_in_its_own_words(tmp_path, monkeypatch):
    monkeypatch.delenv(cs.FLAG, raising=False)
    monkeypatch.setattr(cs, "load_keys", lambda root: (object(), b"\x01" * 32))
    with pytest.raises(PermissionError, match="developer preview"):
        Page(tmp_path)._companion_service()


def test_a_status_that_cant_start_is_still_available(tmp_path, monkeypatch):
    monkeypatch.setenv(cs.FLAG, "1")
    monkeypatch.setattr(cs, "load_keys", lambda root: None)
    status = Page(tmp_path).companion_status()
    assert status["available"] is True and status["ready"] is False


def test_a_ready_status_says_available_and_ready(page):
    status = page.companion_status()
    assert status["available"] is True and status["ready"] is True
    assert status["relay"] == {"set": False, "connected": False}


def test_the_relay_link_is_made_with_the_relays_host_and_port_and_named_in_the_code(page, link):
    status = page.companion_set_on(True)
    [made] = link.made
    handler, _, host, port, phones, enabled = made.args
    assert (host, port) == ("10.0.0.9", 8765) and made.started
    assert phones == page._companion_phone_keys and enabled == page._companion_on
    assert status["relay"] == {"set": True, "connected": False}
    made.connected = True
    assert page.companion_status()["relay"] == {"set": True, "connected": True}
    qr = pairing.parse_qr(page.companion_pair()["qr"])
    assert qr["a"][-1] == "relay://10.0.0.9:8765/rt0123"
    page.companion_shutdown()
    assert made.stopped and page._companion_state()["link"] is None


def test_a_relay_named_after_the_link_started_isnt_put_in_the_code(page, link, monkeypatch):
    monkeypatch.delenv(cs.RELAY)
    port = page.companion_set_on(True)["port"]
    assert link.made == []
    monkeypatch.setenv(cs.RELAY, "10.0.0.9:8765")  # set now, but no link runs
    assert pairing.parse_qr(page.companion_pair()["qr"])["a"] == [f"127.0.0.1:{port}"]


def test_a_link_left_running_after_the_relay_is_unset_isnt_put_in_the_code(page, link, monkeypatch):
    port = page.companion_set_on(True)["port"]
    assert len(link.made) == 1
    monkeypatch.delenv(cs.RELAY)
    assert pairing.parse_qr(page.companion_pair()["qr"])["a"] == [f"127.0.0.1:{port}"]


def test_a_paired_phones_monitor_key_is_given_to_the_link(page):
    key = bytes(range(65))
    page._companion_state()["service"] = FakeService([{"device_keys": {"monitor": pairing.b64(key)}},
                                                      {"device_keys": None}])
    assert page._companion_phone_keys() == [key]


def test_stopping_drops_the_phones_and_a_state_without_a_service_stops_too(page):
    svc = FakeService()
    page._companion_state()["service"] = svc
    page._companion_stop()
    assert svc.dropped == [None]
    page._companion_state()["service"] = None
    page._companion_stop()  # nothing to drop


def test_shutdown_stops_what_runs_and_makes_nothing_otherwise(page, tmp_path):
    page.companion_set_on(True)
    page.companion_shutdown()
    assert page._companion_state()["listener"] is None and page._companion_state()["on"] is False
    fresh = Page(tmp_path / "fresh")
    fresh.companion_shutdown()
    assert getattr(fresh, "_companion", None) is None


def test_a_failed_start_turns_it_off_and_says_why(page, monkeypatch):
    def broken() -> None:
        raise OSError("no port")

    monkeypatch.setattr(page, "_companion_start", broken)
    with pytest.raises(OSError, match="no port"):
        page.companion_set_on(True)
    assert page._companion_state()["on"] is False


def test_pairing_needs_a_running_listener_even_when_on(page):
    page._companion_state()["on"] = True
    with pytest.raises(PermissionError, match="Turn on"):
        page.companion_pair()


def test_pairing_with_no_address_a_phone_can_reach_is_refused(page):
    state = page._companion_state()
    state["on"] = True
    state["listener"] = SimpleNamespace(bound=[], port=4321, stop=lambda: None)
    with pytest.raises(PermissionError, match="private network a phone can reach"):
        page.companion_pair()


def test_a_pairing_refusal_is_given_in_its_own_words(page):
    state = page._companion_state()
    state["on"], state["service"] = True, FakeService(pair_error="Three phones are waiting already")
    state["listener"] = SimpleNamespace(bound=["127.0.0.1"], port=4321, stop=lambda: None)
    with pytest.raises(PermissionError, match="^Three phones are waiting already$"):
        page.companion_pair()


def test_an_unknown_grant_is_refused_by_name(page):
    with pytest.raises(ValueError, match="grant should be one of monitor, monitor_and_run"):
        page.companion_decide("pr_x", True, grant="everything")


def test_cancelling_a_pairing_gives_the_status(page):
    status = page.companion_cancel_pair("pr_x")
    assert status["available"] is True and status["ready"] is True


def test_an_allow_the_list_refuses_is_given_in_its_own_words(page, monkeypatch):
    def refuse(self: Any, schedule_id: str) -> None:
        raise NotAllowed("changed", "The notebook changed since it was allowed")

    monkeypatch.setattr(cs.AllowList, "allow", refuse)
    with pytest.raises(ValueError, match="^The notebook changed since it was allowed$"):
        page.companion_allow("s_nb", True)


@pytest.mark.parametrize(("raw", "want"), [("h:1", ("h", 1)), ("h:65535", ("h", 65535)), ("h:65536", None)])
def test_a_relay_port_is_1_to_65535(monkeypatch, raw, want):
    monkeypatch.setenv(cs.RELAY, raw)
    assert cs.relay_address() == want


def test_an_unknown_grant_is_refused_before_anything_else_is_asked(tmp_path, monkeypatch):
    monkeypatch.delenv(cs.FLAG, raising=False)  # the service isn't even reached
    with pytest.raises(ValueError, match="grant should be one of"):
        Page(tmp_path).companion_decide("pr_x", True, grant="everything")
