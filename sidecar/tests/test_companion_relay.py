"""The blind relay (MC-008): who may connect, what it forwards, and that it never reads or keeps
a frame. Real sockets on 127.0.0.1."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from fabric_desktop.companion import relay as R
from fabric_desktop.companion import ws

KEY = base64.b64encode(b"0123456789abcdef").decode()


class Client:
    """A WebSocket client as the PC's relay link or the phone would be (masked frames)."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.reader, self.writer, self.buffer = reader, writer, b""

    @classmethod
    async def open(cls, port: int, path: str = R.PATH) -> Client:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write((f"GET {path} HTTP/1.1\r\nHost: x\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n"
                      f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {KEY}\r\n\r\n").encode())
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 3)
        assert b" 101 " in head, head
        return cls(reader, writer)

    async def send(self, payload: bytes) -> None:
        self.writer.write(ws.client_frame(ws.OP_BINARY, payload))
        await self.writer.drain()

    async def send_json(self, value: dict[str, Any]) -> None:
        await self.send(json.dumps(value).encode())

    async def recv(self, timeout: float = 3) -> bytes:
        async def one() -> bytes:
            while True:
                if len(self.buffer) >= 2:
                    n, at = self.buffer[1] & 0x7F, 2
                    if n == 126:
                        n, at = int.from_bytes(self.buffer[2:4], "big"), 4
                    elif n == 127:
                        n, at = int.from_bytes(self.buffer[2:10], "big"), 10
                    if len(self.buffer) >= at + n:
                        payload, self.buffer = self.buffer[at:at + n], self.buffer[at + n:]
                        return payload
                chunk = await self.reader.read(65536)
                if not chunk:
                    raise ConnectionError("closed")
                self.buffer += chunk
        return await asyncio.wait_for(one(), timeout)

    async def recv_json(self) -> dict[str, Any]:
        return json.loads(await self.recv())

    async def closed(self) -> bool:
        try:
            while True:
                await self.recv(2)
        except (ConnectionError, TimeoutError, asyncio.IncompleteReadError):
            return True

    def close(self) -> None:
        self.writer.close()


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class PCKey:
    def __init__(self) -> None:
        self.key = Ed25519PrivateKey.generate()
        self.public = self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.id = R.routing_id(self.public)

    async def connect(self, port: int, phones: list[str]) -> tuple[Client, dict[str, Any]]:
        c = await Client.open(port)
        challenge = R.unb64((await c.recv_json())["c"])
        await c.send_json({"role": "pc", "key": b64(self.public), "sig": b64(self.key.sign(b"kfrelay:pc|" + challenge)),
                           "phones": phones})
        return c, await c.recv_json()


class PhoneKey:
    def __init__(self) -> None:
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.public = self.key.public_key().public_bytes(serialization.Encoding.X962,
                                                         serialization.PublicFormat.UncompressedPoint)
        self.hash = R.phone_hash(self.public)

    async def connect(self, port: int, pc_id: str, signer: PhoneKey | None = None) -> tuple[Client, dict[str, Any]]:
        c = await Client.open(port)
        challenge = R.unb64((await c.recv_json())["c"])
        sig = (signer or self).key.sign(b"kfrelay:phone|" + pc_id.encode() + b"|" + challenge, ec.ECDSA(hashes.SHA256()))
        await c.send_json({"role": "phone", "pc": pc_id, "key": b64(self.public), "sig": b64(sig)})
        return c, await c.recv_json()


def relayed(body: Callable[[R.Relay, int], Awaitable[None]]) -> None:
    async def main() -> None:
        relay = R.Relay()
        server = await relay.serve("127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        try:
            await body(relay, port)
        finally:
            server.close()
    asyncio.run(main())


def test_frames_go_both_ways_and_nothing_is_kept(caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]) -> None:
    caplog.set_level(logging.DEBUG)

    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, ready = await pc.connect(port, [phone.hash])
        assert ready == {"t": "ready", "id": pc.id}
        p, ready = await phone.connect(port, pc.id)
        assert ready["t"] == "ready"
        opened = await link.recv()
        assert opened[0] == R.OPEN and opened[9:] == bytes.fromhex(phone.hash)
        channel = int.from_bytes(opened[1:9], "big")
        await p.send(b"noise message one: secret-plaintext-marker")
        got = await link.recv()
        assert got == R.pc_frame(R.DATA, channel, b"noise message one: secret-plaintext-marker")
        await link.send(R.pc_frame(R.DATA, channel, b"answer"))
        assert await p.recv() == b"answer"
        p.close()
        assert await link.recv() == R.pc_frame(R.CLOSE, channel)
        assert "secret-plaintext-marker" not in repr(vars(relay)) and all(isinstance(v, int) for v in relay.stats.values())
        link.close()

    relayed(body)
    assert "secret-plaintext-marker" not in caplog.text + "".join(capsys.readouterr())


@pytest.mark.parametrize("case", ["unknown_phone", "pc_offline", "bad_phone_signature", "wrong_pc_signed"])
def test_phones_that_may_not_connect(case: str) -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone, other = PCKey(), PhoneKey(), PhoneKey()
        if case != "pc_offline":
            link, _ = await pc.connect(port, [phone.hash])  # noqa: F841 - held open
        who, signer = {"unknown_phone": (other, None), "pc_offline": (phone, None),
                       "bad_phone_signature": (phone, other), "wrong_pc_signed": (phone, None)}[case]
        target = pc.id if case != "wrong_pc_signed" else PCKey().id
        c, answer = await who.connect(port, target, signer)
        want = {"unknown_phone": "unknown_phone", "pc_offline": "pc_offline", "bad_phone_signature": "bad_signature",
                "wrong_pc_signed": "pc_offline"}[case]
        assert answer == {"t": "error", "code": want}
        assert await c.closed()

    relayed(body)


def test_a_pc_must_sign_its_own_challenge() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, other = PCKey(), PCKey()
        c = await Client.open(port)
        challenge = R.unb64((await c.recv_json())["c"])
        await c.send_json({"role": "pc", "key": b64(pc.public), "sig": b64(other.key.sign(b"kfrelay:pc|" + challenge)),
                           "phones": []})
        assert await c.recv_json() == {"t": "error", "code": "bad_signature"}
        assert relay.pcs == {}
        replay = await Client.open(port)
        await replay.recv_json()  # a new challenge: an old signature is useless
        await replay.send_json({"role": "pc", "key": b64(pc.public), "sig": b64(pc.key.sign(b"kfrelay:pc|" + challenge)),
                                "phones": []})
        assert await replay.recv_json() == {"t": "error", "code": "bad_signature"}

    relayed(body)


def test_a_new_phone_list_drops_removed_phones() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, _ = await pc.connect(port, [phone.hash])
        p, _ = await phone.connect(port, pc.id)
        await link.recv()  # open
        await link.send(R.pc_frame(R.PHONES, 0, json.dumps({"phones": []}).encode()))
        assert await p.closed()
        again, answer = await phone.connect(port, pc.id)
        assert answer == {"t": "error", "code": "unknown_phone"}

    relayed(body)


def test_the_pc_can_drop_one_phone() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, _ = await pc.connect(port, [phone.hash])
        p, _ = await phone.connect(port, pc.id)
        channel = int.from_bytes((await link.recv())[1:9], "big")
        await link.send(R.pc_frame(R.CLOSE, channel))
        assert await p.closed()

    relayed(body)


def test_a_reconnected_pc_replaces_the_old_link() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        old, _ = await pc.connect(port, [phone.hash])
        p, _ = await phone.connect(port, pc.id)
        await old.recv()
        new, ready = await pc.connect(port, [phone.hash])
        assert ready["t"] == "ready"
        assert await old.closed() and await p.closed()  # its phones reconnect through the new link
        p2, ready = await phone.connect(port, pc.id)
        assert ready["t"] == "ready" and (await new.recv())[0] == R.OPEN

    relayed(body)


def test_frames_for_an_unknown_channel_go_nowhere() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, _ = await pc.connect(port, [phone.hash])
        p, _ = await phone.connect(port, pc.id)
        channel = int.from_bytes((await link.recv())[1:9], "big")
        await link.send(R.pc_frame(R.DATA, channel + 99, b"stray"))
        await link.send(R.pc_frame(R.DATA, channel, b"real"))
        assert await p.recv() == b"real"

    relayed(body)


def test_limits_per_phone_key_and_per_pc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(R, "PER_KEY", 2)
    monkeypatch.setattr(R, "MAX_PHONES", 2)

    async def body(relay: R.Relay, port: int) -> None:
        pc, phones = PCKey(), [PhoneKey() for _ in range(3)]
        link, _ = await pc.connect(port, [p.hash for p in phones])  # noqa: F841 - held open
        held = [await phones[0].connect(port, pc.id), await phones[1].connect(port, pc.id)]
        assert [answer["t"] for _, answer in held] == ["ready", "ready"]
        assert (await phones[2].connect(port, pc.id))[1] == {"t": "error", "code": "busy"}
        for _ in range(2):
            await phones[2].connect(port, pc.id)
        assert (await phones[2].connect(port, pc.id))[1] == {"t": "error", "code": "rate_limited"}

    relayed(body)


@pytest.mark.parametrize("hello", [b"not json", b"[]", json.dumps({"role": "admin"}).encode(),
                                   json.dumps({"role": "pc", "key": "short", "sig": "x"}).encode(),
                                   json.dumps({"role": "phone", "pc": "x" * 64, "key": 5}).encode(),
                                   json.dumps({"role": "pc", "key": b64(bytes(32)), "sig": "AAAA", "phones": ["nothex"]}).encode()])
def test_bad_hellos_are_refused(hello: bytes) -> None:
    async def body(relay: R.Relay, port: int) -> None:
        c = await Client.open(port)
        await c.recv_json()
        await c.send(hello)
        answer = await c.recv_json()
        assert answer["t"] == "error"
        assert await c.closed()
        assert relay.pcs == {}

    relayed(body)


def test_silence_after_the_upgrade_is_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(R, "DEADLINE", 0.3)

    async def body(relay: R.Relay, port: int) -> None:
        c = await Client.open(port)
        await c.recv_json()
        assert (await c.recv_json()) == {"t": "error", "code": "timeout"}
        assert relay._unauthenticated == 0

    relayed(body)


def test_the_companion_path_isnt_the_relay() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write((f"GET {ws.PATH} HTTP/1.1\r\nHost: x\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n"
                      f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {KEY}\r\n\r\n").encode())
        assert (await asyncio.wait_for(reader.read(100), 3)).startswith(b"HTTP/1.1 400")

    relayed(body)


def test_a_frame_past_the_limit_ends_the_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, _ = await pc.connect(port, [phone.hash])
        p, _ = await phone.connect(port, pc.id)
        await link.recv()
        await p.send(b"x" * (R.MAX_FRAME + 1))
        assert await p.closed()

    relayed(body)


def test_an_oversized_frame_is_refused_from_its_header_before_its_body_comes() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, _ = await pc.connect(port, [phone.hash])
        p, _ = await phone.connect(port, pc.id)
        await link.recv()
        head = ws.client_frame(ws.OP_BINARY, b"x" * (R.MAX_FRAME + 1))[:14]  # 2 + 8 length + 4 mask: no body
        p.writer.write(head)
        await p.writer.drain()
        assert json.loads(await p.recv(timeout=1)) == {"t": "error", "code": "too_large"}  # from the header alone

    relayed(body)


def test_a_phone_that_stops_reading_never_holds_up_another_and_is_dropped() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, slow, quick = PCKey(), PhoneKey(), PhoneKey()
        link, _ = await pc.connect(port, [slow.hash, quick.hash])
        s, _ = await slow.connect(port, pc.id)
        slow_ch = int.from_bytes((await link.recv())[1:9], "big")
        q, _ = await quick.connect(port, pc.id)
        quick_ch = int.from_bytes((await link.recv())[1:9], "big")
        big = b"y" * 60000
        for _ in range(600):  # ~36 MB: far more than the slow phone's socket buffers and queue hold
            await link.send(R.pc_frame(R.DATA, slow_ch, big))
        await link.send(R.pc_frame(R.DATA, quick_ch, b"for the quick phone"))
        assert await q.recv(timeout=3) == b"for the quick phone"
        assert await link.recv(timeout=10) == R.pc_frame(R.CLOSE, slow_ch)  # fell too far behind: dropped

    relayed(body)


@pytest.mark.parametrize(("host", "allowed"), [
    ("192.168.1.20", True), ("10.0.0.5", True), ("127.0.0.1", True), ("fd00::1", True), ("fe80::1", True),
    ("0.0.0.0", False), ("::", False), ("8.8.8.8", False), ("2001:4860:4860::8888", False),  # noqa: S104 - refused
    ("::ffff:8.8.8.8", False), ("::ffff:192.168.1.20", True), ("100.64.0.1", False), ("relay.example.com", False)])
def test_the_poc_relay_listens_only_on_one_private_address(host: str, allowed: bool) -> None:
    assert (R.host_problem(host) == "") is allowed


def test_a_phone_queue_holds_phone_queue_frames_and_the_next_drops_the_phone() -> None:
    class Line:
        aborted = False

        def abort(self) -> None:
            self.aborted = True

    assert R.PHONE_QUEUE * R.MAX_FRAME <= 4 * 1024 * 1024 + 64 * 9  # at most about 4 MB held for one phone

    async def body() -> None:
        line = Line()
        phone = R.Phone(1, "h" * 64, line, None)  # type: ignore[arg-type]
        for _ in range(R.PHONE_QUEUE):
            phone.deliver(b"x")
        assert not line.aborted and phone.outbox.qsize() == R.PHONE_QUEUE
        phone.deliver(b"x")
        assert line.aborted
    asyncio.run(body())


def test_a_phone_that_leaves_leaves_no_task_behind() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, _ = await pc.connect(port, [phone.hash])
        p, _ = await phone.connect(port, pc.id)
        channel = int.from_bytes((await link.recv())[1:9], "big")
        pumps = lambda: [t for t in asyncio.all_tasks() if "pump" in repr(t.get_coro())]  # noqa: E731
        assert len(pumps()) == 1
        p.close()
        assert await link.recv() == R.pc_frame(R.CLOSE, channel)
        await asyncio.sleep(0.05)
        assert pumps() == []

    relayed(body)
