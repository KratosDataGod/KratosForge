"""Which addresses the companion listener may bind (MC-003): Private or Domain networks only."""

from __future__ import annotations

import json
from typing import Any

import pytest

from fabric_desktop.companion import netprofile as np


def answer(profiles: Any, addresses: Any) -> str:
    return json.dumps({"profiles": profiles, "addresses": addresses})


HOME = answer([{"InterfaceIndex": 7, "InterfaceAlias": "Wi-Fi", "NetworkCategory": 1},
               {"InterfaceIndex": 9, "InterfaceAlias": "Ethernet", "NetworkCategory": 0},
               {"InterfaceIndex": 12, "InterfaceAlias": "Tailscale", "NetworkCategory": "Private"},
               {"InterfaceIndex": 14, "InterfaceAlias": "Corp", "NetworkCategory": 2}],
              [{"InterfaceIndex": 7, "IPAddress": "192.168.1.20"},
               {"InterfaceIndex": 7, "IPAddress": "fe80::1%7"},
               {"InterfaceIndex": 7, "IPAddress": "fd12:3456::20"},
               {"InterfaceIndex": 7, "IPAddress": "2001:db8::20"},
               {"InterfaceIndex": 9, "IPAddress": "10.0.0.5"},
               {"InterfaceIndex": 12, "IPAddress": "100.101.102.103"},
               {"InterfaceIndex": 14, "IPAddress": "172.16.4.4"},
               {"InterfaceIndex": 1, "IPAddress": "127.0.0.1"},
               {"InterfaceIndex": 99, "IPAddress": "192.168.50.1"}])


def test_only_private_and_domain_networks() -> None:
    got = np.snapshot(ask=lambda: HOME)
    assert [a.ip for a in got] == ["172.16.4.4", "192.168.1.20", "fd12:3456::20", "fe80::1"]
    assert {a.category for a in got} == {"Private", "DomainAuthenticated"}


def test_a_vpn_range_needs_the_adapter_named() -> None:
    assert "100.101.102.103" not in [a.ip for a in np.snapshot(ask=lambda: HOME)]
    assert "100.101.102.103" in [a.ip for a in np.snapshot(frozenset({"Tailscale"}), ask=lambda: HOME)]


def test_an_interface_on_a_public_network_too_is_public() -> None:
    raw = answer([{"InterfaceIndex": 7, "InterfaceAlias": "Wi-Fi", "NetworkCategory": 1},
                  {"InterfaceIndex": 7, "InterfaceAlias": "Wi-Fi", "NetworkCategory": 0}],
                 [{"InterfaceIndex": 7, "IPAddress": "192.168.1.20"}])
    assert np.snapshot(ask=lambda: raw) == []


@pytest.mark.parametrize("ip", ["0.0.0.0", "::", "127.0.0.1", "::1", "8.8.8.8", "224.0.0.1", "240.0.0.1",  # noqa: S104
                                "2001:4860::1", "not an ip", "100.64.0.1"])
def test_addresses_that_never_qualify(ip: str) -> None:
    assert np.qualifies(ip, "Private", "Wi-Fi") is False


@pytest.mark.parametrize("raw", ["", "not json", "[]", json.dumps({"profiles": 5, "addresses": []}),
                                 answer([{"InterfaceIndex": "7", "NetworkCategory": 1}], [{"InterfaceIndex": 7, "IPAddress": "192.168.1.2"}]),
                                 answer([{"InterfaceIndex": 7, "NetworkCategory": "Weird"}], [{"InterfaceIndex": 7, "IPAddress": "192.168.1.2"}]),
                                 answer([], [{"InterfaceIndex": 7, "IPAddress": 5}])])
def test_anything_unexpected_gives_no_addresses(raw: str) -> None:
    assert np.snapshot(ask=lambda: raw) == []


def test_single_objects_are_read_like_lists() -> None:
    raw = answer({"InterfaceIndex": 7, "InterfaceAlias": "Wi-Fi", "NetworkCategory": 1},
                 {"InterfaceIndex": 7, "IPAddress": "192.168.1.20"})
    assert [a.ip for a in np.snapshot(ask=lambda: raw)] == ["192.168.1.20"]


def test_failing_to_ask_gives_none() -> None:
    def boom() -> str:
        raise OSError("no powershell")

    assert np.snapshot(ask=boom) == []


def test_off_windows_there_are_no_addresses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(np.sys, "platform", "linux")
    assert np.snapshot() == []
