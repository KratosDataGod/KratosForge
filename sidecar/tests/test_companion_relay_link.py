"""The PC's link to the relay (MC-008): a phone paired on the LAN reconnects through the relay and
its calls get the same checks; a phone removed on the PC is dropped by the relay too."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from fabric_desktop.companion import listener as lst
from fabric_desktop.companion import noise, pairing
from fabric_desktop.companion import relay as R
from fabric_desktop.companion import relay_link as L
from fabric_desktop.companion.netprofile import Address
from fabric_desktop.companion.service import COMPANION, CompanionService
from fabric_desktop.integrations.store import IntegrationStore

from test_companion_relay import Client  # noqa: E402 - the relay tests' WebSocket client
from test_companion_service import FakeService, Phone, Switch, pair_and_allow  # noqa: E402

RELAY_KEY = bytes(range(32))


@pytest.fixture(autouse=True)
def quick(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ProgramData", str(tmp_path / "programdata"))
    monkeypatch.setattr(lst, "PER_IP", 1000)
    monkeypatch.setattr(R, "PER_IP", 1000)
    monkeypatch.setattr(L, "RECHECK", 0.1)
    monkeypatch.setattr("fabric_desktop.companion.service.DECISION_POLL", 0.02)


class RelayThread:
    def __init__(self) -> None:
        self.relay = R.Relay()
        self.loop = asyncio.new_event_loop()
        self.port = 0
        ready = threading.Event()

        def run() -> None:
            async def main() -> None:
                server = await self.relay.serve("127.0.0.1", 0)
                self.port = server.sockets[0].getsockname()[1]
                ready.set()
                await asyncio.Event().wait()
            with __import__("contextlib").suppress(RuntimeError):
                self.loop.run_until_complete(main())

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        ready.wait(5)

    def stop(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)


@pytest.fixture
def world(tmp_path: Any) -> Iterator[dict[str, Any]]:
    store, svc, switch = IntegrationStore(tmp_path / "i.sqlite"), FakeService(), Switch()
    from fabric_desktop.integrations.audit import IntegrationAudit
    audit = IntegrationAudit(store, tmp_path / "audit")
    companion = CompanionService(svc, store, (noise.KeyPair.generate(), RELAY_KEY), switch, audit=audit.record)
    li = lst.Listener(companion.handle, lambda: [Address("127.0.0.1", "lo", "Private")], allow_loopback=True)
    li.start()
    relay = RelayThread()

    def phones() -> list[bytes]:
        return [pairing.unb64(c["device_keys"]["monitor"], 65) for c in store.clients() if c["kind"] == COMPANION]

    link = L.RelayLink(companion.handle, RELAY_KEY, "127.0.0.1", relay.port, phones)
    link.start()
    assert _wait(lambda: link.connected)
    yield {"companion": companion, "listener": li, "relay": relay, "link": link, "svc": svc, "audit": audit, "store": store}
    link.stop()
    li.stop()
    relay.stop()


def _wait(cond: Any, timeout: float = 5) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


async def through_relay(port: int, routing_id: str, phone: Phone, calls: list[tuple[str, dict[str, Any], bool]]
                        ) -> list[dict[str, Any]] | dict[str, Any]:
    from fabric_desktop.companion import channel as ch
    c = await Client.open(port)
    challenge = pairing.unb64((await c.recv_json())["c"])
    sig = phone.monitor.sign(b"kfrelay:phone|" + routing_id.encode() + b"|" + challenge, ec.ECDSA(hashes.SHA256()))
    await c.send_json({"role": "phone", "pc": routing_id, "key": pairing.b64(phone.public(phone.monitor)),
                       "sig": pairing.b64(sig)})
    answer = await c.recv_json()
    if answer["t"] != "ready":
        return answer
    did = phone.device_id
    hs = noise.Handshake(noise.KK, True, phone.noise, remote_static=phone.pc_key, prologue=b"kfcompanion:1|" + did.encode())
    await c.send(b"K" + bytes([len(did)]) + did.encode() + hs.write())
    hs.read(await c.recv())
    assert hs.session is not None
    s = hs.session
    out = []
    for n, (call, args, command) in enumerate(calls):
        request: dict[str, Any] = {"n": n, "call": call, "args": args}
        if command:
            rid = f"req-relay-{n:04d}"
            request |= {"request_id": rid, "sig": pairing.b64(phone.operational.sign(
                ch.statement(s.handshake_hash, rid, call, args.get("id", "")), ec.ECDSA(hashes.SHA256())))}
        await c.send(s.encrypt(json.dumps(request).encode()))
        out.append(json.loads(s.decrypt(await c.recv())))
    c.close()
    return out


def test_a_paired_phone_works_through_the_relay(world: dict[str, Any]) -> None:
    phone = Phone()
    pair_and_allow(world["companion"], world["listener"], phone)
    assert _wait(lambda: len(next(iter(world["relay"].relay.pcs.values())).phones) == 1)
    out = asyncio.run(through_relay(world["relay"].port, world["link"].routing_id, phone,
                                    [("companion_list_runs", {}, False), ("companion_cancel_run", {"id": "sql:ex_1"}, True)]))
    assert isinstance(out, list) and out[0]["ok"] and out[1]["ok"]
    assert world["svc"].cancelled == ["ex_1"]
    channels = {r["channel"] for r in world["audit"].recent(10, phone.device_id)}
    assert channels == {"companion-relay"}


def test_a_removed_phone_is_dropped_by_the_relay(world: dict[str, Any]) -> None:
    phone = Phone()
    pair_and_allow(world["companion"], world["listener"], phone)
    assert _wait(lambda: len(next(iter(world["relay"].relay.pcs.values())).phones) == 1)
    world["store"].revoke_client(phone.device_id)
    assert _wait(lambda: len(next(iter(world["relay"].relay.pcs.values())).phones) == 0)
    out = asyncio.run(through_relay(world["relay"].port, world["link"].routing_id, phone, []))
    assert out == {"t": "error", "code": "unknown_phone"}


def test_an_unpaired_phone_never_reaches_the_pc(world: dict[str, Any]) -> None:
    out = asyncio.run(through_relay(world["relay"].port, world["link"].routing_id, Phone(), []))
    assert out == {"t": "error", "code": "unknown_phone"}


def test_server_frames_only() -> None:
    from fabric_desktop.companion import ws
    assert L.decode_server(ws.encode(ws.OP_BINARY, b"hi")) == (ws.Frame(ws.OP_BINARY, b"hi"), 4)
    assert L.decode_server(b"\x82") is None
    with pytest.raises(ws.WsError):
        L.decode_server(ws.client_frame(ws.OP_BINARY, b"hi"))  # a masked frame isn't from a server
