"""The companion put together (MC-005/006 wiring): a phone pairs through the listener from the QR
code, the person allows it on the PC, the phone reconnects with KK and calls capabilities, and a
removed, expired or unknown phone gets nowhere. Real sockets on 127.0.0.1; the phone is Python here
(mobile/test/interop.test.mjs does the same with the phone's TypeScript)."""

from __future__ import annotations

import base64
import json
import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from fabric_desktop.companion import channel as ch
from fabric_desktop.companion import listener as lst
from fabric_desktop.companion import noise, pairing, ws
from fabric_desktop.companion.feed import RunFeed, run
from fabric_desktop.companion.netprofile import Address
from fabric_desktop.companion.service import CompanionService
from fabric_desktop.integrations.store import IntegrationStore

KEY = base64.b64encode(b"0123456789abcdef").decode()


@pytest.fixture(autouse=True)
def no_policy(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ProgramData", str(tmp_path / "programdata"))
    monkeypatch.setattr(lst, "PER_IP", 1000)
    monkeypatch.setattr("fabric_desktop.companion.service.DECISION_POLL", 0.02)


class FakeService:
    def __init__(self) -> None:
        self.cancelled: list[str] = []
        self._companion_feed = RunFeed(self, sources={
            "sql_runs": lambda s, now: [run("sql", "ex_1", "SQL query", "cancelled" if s.cancelled else "running",
                                            can_cancel=True, now=now)]})

    def sql_cancel(self, native: str) -> dict[str, Any]:
        self.cancelled.append(native)
        return {}


class Switch:
    on = True

    def __call__(self) -> bool:
        return self.on


@pytest.fixture
def setup(tmp_path: Any) -> Iterator[tuple[CompanionService, lst.Listener, Switch, FakeService]]:
    store, svc, switch = IntegrationStore(tmp_path / "i.sqlite"), FakeService(), Switch()
    from fabric_desktop.integrations.audit import IntegrationAudit
    companion = CompanionService(svc, store, (noise.KeyPair.generate(), b"\x01" * 32), switch,
                                 audit=IntegrationAudit(store, tmp_path / "audit").record)
    li = lst.Listener(companion.handle, lambda: [Address("127.0.0.1", "lo", "Private")], allow_loopback=True)
    li.start()
    yield companion, li, switch, svc
    li.stop()


class WsClient:
    def __init__(self, port: int):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.s.sendall((f"GET {ws.PATH} HTTP/1.1\r\nHost: x\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n"
                        f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {KEY}\r\n\r\n").encode())
        got = b""
        while not got.endswith(b"\r\n\r\n"):
            got += self.s.recv(1)
        assert b" 101 " in got

    def send(self, payload: bytes) -> None:
        self.s.sendall(ws.client_frame(ws.OP_BINARY, payload))

    def recv(self, timeout: float = 5) -> bytes:
        self.s.settimeout(timeout)
        head = self._exact(2)
        n = head[1] & 0x7F
        if n == 126:
            n = int.from_bytes(self._exact(2), "big")
        elif n == 127:
            n = int.from_bytes(self._exact(8), "big")
        return self._exact(n)

    def _exact(self, n: int) -> bytes:
        out = b""
        while len(out) < n:
            chunk = self.s.recv(n - len(out))
            if not chunk:
                raise ConnectionError("closed")
            out += chunk
        return out

    def closed(self) -> bool:
        try:
            self.recv(3)
        except (ConnectionError, OSError):
            return True
        return False


class Phone:
    def __init__(self) -> None:
        self.noise = noise.KeyPair.generate()
        self.monitor = ec.generate_private_key(ec.SECP256R1())
        self.operational = ec.generate_private_key(ec.SECP256R1())
        self.device_id = ""
        self.pc_key = b""

    @staticmethod
    def public(key: ec.EllipticCurvePrivateKey) -> bytes:
        return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)

    def pair(self, port: int, qr: str) -> tuple[WsClient, str, noise.Session]:
        q = pairing.parse_qr(qr)
        self.pc_key = q["pc"]
        c = WsClient(port)
        hs = noise.Handshake(noise.XX_PSK3, True, self.noise, psk=q["k"], prologue=pairing.prologue(q["id"], q["pc"]))
        c.send(b"P" + bytes([len(q["id"])]) + q["id"].encode() + hs.write())
        hs.read(c.recv())
        hello = {"name": "Test phone", "platform": "ios", "monitor_key": pairing.b64(self.public(self.monitor)),
                 "operational_key": pairing.b64(self.public(self.operational)),
                 "signature": pairing.b64(self.monitor.sign(pairing.device_statement(self.noise.public, q["id"]),
                                                            ec.ECDSA(hashes.SHA256())))}
        c.send(hs.write(json.dumps(hello).encode()))
        assert hs.session is not None
        return c, pairing.code(hs.session.handshake_hash), hs.session

    def connect(self, port: int, device_id: str | None = None) -> tuple[WsClient, noise.Session]:
        did = device_id or self.device_id
        c = WsClient(port)
        hs = noise.Handshake(noise.KK, True, self.noise, remote_static=self.pc_key,
                             prologue=b"kfcompanion:1|" + did.encode())
        c.send(b"K" + bytes([len(did)]) + did.encode() + hs.write())
        hs.read(c.recv())
        assert hs.session is not None
        return c, hs.session

    def call(self, c: WsClient, s: noise.Session, call: str, args: dict[str, Any] | None = None,
             command: bool = False) -> dict[str, Any]:
        request: dict[str, Any] = {"n": 1, "call": call, "args": args or {}}
        if command:
            rid = "req-" + str(time.monotonic_ns())
            target = (args or {}).get("id", "")
            request |= {"request_id": rid, "sig": pairing.b64(self.operational.sign(
                ch.statement(s.handshake_hash, rid, call, target), ec.ECDSA(hashes.SHA256())))}
        c.send(s.encrypt(json.dumps(request).encode()))
        return json.loads(s.decrypt(c.recv()))


def pair_and_allow(companion: CompanionService, li: lst.Listener, phone: Phone, grant: str = "monitor_and_run") -> None:
    req = companion.pair(["127.0.0.1:%d" % li.port])
    c, code, session = phone.pair(li.port, req["qr"])
    for _ in range(100):
        waiting = companion.pairings.waiting()
        if waiting:
            break
        time.sleep(0.02)
    assert waiting[0]["code"] == code  # the person compares the same 6 digits
    companion.decide(req["id"], True, grant)
    told = json.loads(session.decrypt(c.recv()))
    assert told["t"] == "paired" and told["grant"] == grant
    phone.device_id = told["device_id"]


def test_pair_then_reconnect_then_read_and_cancel(setup: Any) -> None:
    companion, li, _, svc = setup
    phone = Phone()
    pair_and_allow(companion, li, phone)
    c, s = phone.connect(li.port)
    runs = phone.call(c, s, "companion_list_runs")
    assert runs["ok"] and runs["result"]["runs"][0]["id"] == "sql:ex_1"
    out = phone.call(c, s, "companion_cancel_run", {"id": "sql:ex_1"}, command=True)
    assert out["ok"] and svc.cancelled == ["ex_1"]
    assert [p["name"] for p in companion.phones()] == ["Test phone"]


def test_a_monitor_only_phone_cant_cancel(setup: Any) -> None:
    companion, li, _, svc = setup
    phone = Phone()
    pair_and_allow(companion, li, phone, "monitor")
    c, s = phone.connect(li.port)
    out = phone.call(c, s, "companion_cancel_run", {"id": "sql:ex_1"}, command=True)
    assert out["error"]["code"] == "permission_denied" and svc.cancelled == []


def test_a_denied_phone_is_told_nothing_and_stored_nowhere(setup: Any) -> None:
    companion, li, _, _ = setup
    req = companion.pair([])
    c, _, _ = Phone().pair(li.port, req["qr"])
    for _ in range(100):
        if companion.pairings.waiting():
            break
        time.sleep(0.02)
    companion.decide(req["id"], False)
    assert c.closed() and companion.phones() == []


def test_a_code_works_once(setup: Any) -> None:
    companion, li, _, _ = setup
    req = companion.pair([])
    Phone().pair(li.port, req["qr"])
    with pytest.raises((ConnectionError, OSError)):
        Phone().pair(li.port, req["qr"])  # the secret was burned by the first attempt


def test_removed_expired_and_unknown_phones_get_nowhere(setup: Any) -> None:
    companion, li, _, _ = setup
    phone = Phone()
    pair_and_allow(companion, li, phone)
    companion.store.revoke_client(phone.device_id)
    with pytest.raises((ConnectionError, OSError)):
        phone.connect(li.port)
    with pytest.raises((ConnectionError, OSError)):
        phone.connect(li.port, "cp_nobody")
    other = Phone()
    pair_and_allow(companion, li, other)
    companion.clock = lambda: time.time() + 91 * 86400
    with pytest.raises((ConnectionError, OSError)):
        other.connect(li.port)


def test_another_phones_key_cant_use_a_device_id(setup: Any) -> None:
    companion, li, _, _ = setup
    phone, thief = Phone(), Phone()
    pair_and_allow(companion, li, phone)
    thief.pc_key = phone.pc_key
    with pytest.raises((ConnectionError, OSError)):
        thief.connect(li.port, phone.device_id)  # KK fails: the PC expects the paired phone's key


def test_phones_off_means_no_pairing_and_no_calls(setup: Any) -> None:
    companion, li, switch, _ = setup
    phone = Phone()
    pair_and_allow(companion, li, phone)
    switch.on = False
    with pytest.raises(PermissionError):
        companion.pair([])
    with pytest.raises((ConnectionError, OSError)):
        phone.connect(li.port)


def test_garbage_first_messages_close_the_connection(setup: Any) -> None:
    _, li, _, _ = setup
    for first in (b"", b"X", b"P\x05ab", b"K\x02\xff\xfe" + b"x" * 48, b"P\x00" + b"x" * 32):
        c = WsClient(li.port)
        c.send(first)
        assert c.closed()


def test_calls_during_a_long_command_dont_block_the_listener(setup: Any) -> None:
    companion, li, _, svc = setup
    phone = Phone()
    pair_and_allow(companion, li, phone)
    slow = threading.Event()
    svc.sql_cancel = lambda native: (slow.wait(2), {})[1]  # type: ignore[method-assign]
    c, s = phone.connect(li.port)
    t = threading.Thread(target=phone.call, args=(c, s, "companion_cancel_run", {"id": "sql:ex_1"}, True))
    t.start()
    c2, s2 = phone.connect(li.port)  # a second connection is served meanwhile
    assert phone.call(c2, s2, "companion_get_pc_status")["ok"]
    slow.set()
    t.join(5)
