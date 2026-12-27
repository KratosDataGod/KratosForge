"""More tests of the companion put together (companion/service.py), from a mutation run
(docs/quality/mutation/batch-721.md): the PC's keys kept and read back, the first message's frame at its
edges, what allowing a phone stores and hands back, a phone usable until exactly its end, ending one phone's
connections or all, a second connection of the same phone kept when the first ends, and how long a pairing
waits for the person. Real sockets on 127.0.0.1 where a phone connects; no phone relay is reached."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import pytest

from fabric_desktop import dpapi
from fabric_desktop.companion import noise, pairing
from fabric_desktop.companion import service as svc_mod
from fabric_desktop.companion.listener import Closed
from fabric_desktop.companion.service import CompanionService, _framed, load_keys
from fabric_desktop.integrations.store import IntegrationStore
from tests.module_time import own_time
from tests.test_companion_service import FakeService, Phone, no_policy, setup  # noqa: F401 - fixtures


# ---------------------------------------------------------------- keys


@pytest.fixture
def fake_dpapi(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dpapi, "available", lambda: True)
    monkeypatch.setattr(dpapi, "protect", lambda data, purpose: b"sealed:" + purpose + b":" + data)

    def unprotect(data: bytes, purpose: bytes) -> bytes:
        head = b"sealed:" + purpose + b":"
        if not data.startswith(head):
            raise OSError("another account's data")
        return data[len(head):]
    monkeypatch.setattr(dpapi, "unprotect", unprotect)


def test_keys_are_made_once_kept_sealed_and_read_back(tmp_path: Any, fake_dpapi: None) -> None:
    first = load_keys(tmp_path)
    assert first is not None
    pair, relay = first
    assert len(relay) == 32 and len(pair.private) == 32
    raw = (tmp_path / "companion-keys.bin").read_bytes()
    assert raw.startswith(b"sealed:" + svc_mod.PURPOSE + b":")
    again = load_keys(tmp_path)
    assert again is not None
    assert again[0].private == pair.private and again[0].public == pair.public and again[1] == relay


def test_damaged_keys_are_not_replaced(tmp_path: Any, fake_dpapi: None) -> None:
    (tmp_path / "companion-keys.bin").write_bytes(b"not sealed")
    assert load_keys(tmp_path) is None
    assert (tmp_path / "companion-keys.bin").read_bytes() == b"not sealed"


def test_no_keys_where_they_cant_be_kept(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dpapi, "available", lambda: False)
    assert load_keys(tmp_path) is None
    assert not (tmp_path / "companion-keys.bin").exists()


# ---------------------------------------------------------------- the first message


def test_the_shortest_hello_is_three_bytes() -> None:
    assert _framed(b"P\x00x") == (b"P", "", b"x")
    assert _framed(b"K\x02cpNOISE") == (b"K", "cp", b"NOISE")


@pytest.mark.parametrize("message", [b"", b"P", b"P\x00", b"X\x01ab", b"P\x05ab", b"K\x02\xff\xfeabc"])
def test_anything_else_is_not_a_hello(message: bytes) -> None:
    with pytest.raises(Closed, match="not a companion hello"):
        _framed(message)


# ---------------------------------------------------------------- the PC side


def _companion(tmp_path: Any, clock: Any = time.time) -> CompanionService:
    return CompanionService(FakeService(), IntegrationStore(tmp_path / "i.sqlite"), (noise.KeyPair.generate(), b"\x01" * 32),
                            lambda: True, clock=clock)


def _stored_phone(companion: CompanionService, expires_at: float) -> dict[str, Any]:
    return companion.store.add_companion("Phone", {"noise": pairing.b64(b"\x02" * 32)}, ["READ_METADATA"], expires_at)


def test_a_phone_is_usable_until_exactly_its_end(tmp_path: Any) -> None:
    now = [1000.0]
    companion = _companion(tmp_path, clock=lambda: now[0])
    phone = _stored_phone(companion, 2000.0)
    now[0] = 1999.5
    assert companion._usable(phone["id"])["id"] == phone["id"]
    now[0] = 2000.0
    assert companion._usable(phone["id"]) is None


class _Loop:
    def __init__(self) -> None:
        self.cancelled: list[Any] = []

    def call_soon_threadsafe(self, fn: Any) -> None:
        self.cancelled.append(fn.__self__)


class _Task:
    def cancel(self) -> None:  # only named, never called by the fake loop
        raise AssertionError("cancelled on the wrong thread")


def test_drop_ends_one_phones_connections_or_every_phones(tmp_path: Any) -> None:
    companion = _companion(tmp_path)
    loop, a, b = _Loop(), _Task(), _Task()
    companion._live = {"cp_a": {(loop, a)}, "cp_b": {(loop, b)}}  # type: ignore[dict-item]
    companion.drop("cp_a")
    assert loop.cancelled == [a]
    loop.cancelled.clear()
    companion.drop("cp_nobody")
    assert loop.cancelled == []
    companion.drop()
    assert sorted(map(id, loop.cancelled)) == sorted([id(a), id(b)])


def test_allowing_a_phone_stores_it_for_90_days_and_hands_it_back(setup: Any) -> None:  # noqa: F811
    companion, li, _, _ = setup
    companion.clock = lambda: 5000.0
    phone = Phone()
    req = companion.pair(["127.0.0.1:%d" % li.port])
    c, _, session = phone.pair(li.port, req["qr"])
    for _ in range(250):
        if companion.pairings.waiting():
            break
        time.sleep(0.02)
    client = companion.decide(req["id"], True, "monitor")
    assert client is not None
    told = json.loads(session.decrypt(c.recv()))
    assert client["id"] == told["device_id"] and told["grant"] == "monitor"
    assert client["expires_at"] == told["expires_at"] == 5000.0 + 90 * 86400
    assert client["grants"] == ["READ_METADATA"]


def _wait(cond: Any, seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while not cond() and time.monotonic() < end:
        time.sleep(0.02)


def test_a_second_connection_is_kept_when_the_first_ends(setup: Any) -> None:  # noqa: F811
    from tests.test_companion_service import pair_and_allow
    companion, li, _, _ = setup
    phone = Phone()
    pair_and_allow(companion, li, phone)
    dev = phone.device_id
    c1, _ = phone.connect(li.port)
    c2, s2 = phone.connect(li.port)
    _wait(lambda: len(companion._live.get(dev, ())) == 2)
    assert len(companion._live[dev]) == 2
    c1.s.close()
    _wait(lambda: len(companion._live.get(dev, ())) != 2)
    assert len(companion._live.get(dev, ())) == 1 and companion.connected() == {dev}
    assert phone.call(c2, s2, "companion_get_pc_status")["ok"]
    c2.s.close()
    _wait(lambda: dev not in companion._live)
    assert dev not in companion._live and companion.connected() == set()


# ---------------------------------------------------------------- waiting for the person


class _Conn:
    def __init__(self) -> None:
        self.sent: list[bytes] = []

    async def send(self, data: bytes) -> None:
        self.sent.append(data)

    async def recv(self) -> bytes:
        return b"third"

    def authenticated(self) -> None:
        pass


class _Pairings:
    def __init__(self, state: str) -> None:
        self.polls, self._state = 0, state

    def first(self, request_id: str, message: bytes) -> bytes:
        return b"second"

    def third(self, request_id: str, message: bytes) -> None:
        pass

    def session(self, request_id: str) -> object:
        return object()

    def state(self, request_id: str) -> str:
        self.polls += 1
        return self._state


def _ticks(*values: float) -> Any:
    it = iter(values)
    return lambda: next(it, 10_000.0)


def test_a_pairing_waits_120_and_5_seconds_for_the_person(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc_mod, "DECISION_POLL", 0)
    monkeypatch.setattr(own_time(monkeypatch, svc_mod), "monotonic", _ticks(0.0, 124.9, 125.0))
    companion, conn, pairings = _companion(tmp_path), _Conn(), _Pairings("approval")
    companion.pairings = pairings  # type: ignore[assignment]
    asyncio.run(companion._pair(conn, "pr_1", b"first", "companion-lan"))
    assert pairings.polls == 1 and conn.sent == [b"second"]


def test_a_paired_request_whose_phone_wasnt_stored_tells_the_phone_nothing(tmp_path: Any,
                                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc_mod, "DECISION_POLL", 0)
    monkeypatch.setattr(own_time(monkeypatch, svc_mod), "monotonic", _ticks(0.0, 1.0, 200.0))
    companion, conn, pairings = _companion(tmp_path), _Conn(), _Pairings("paired")
    companion.pairings = pairings  # type: ignore[assignment]
    asyncio.run(companion._pair(conn, "pr_1", b"first", "companion-lan"))
    assert pairings.polls == 1 and conn.sent == [b"second"]
