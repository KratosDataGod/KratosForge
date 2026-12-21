"""The PC's link to a companion relay (MC-008; MC-ADR-007).

The PC opens one outbound WebSocket to the relay (relay.py), signs the relay's challenge with its
Ed25519 relay key and names the phones it lets in: the SHA-256 of each paired phone's monitor key,
sent again whenever that list changes (a phone removed is dropped by the relay at once, and
refused by the PC anyway). Each phone the relay connects becomes a ``RelayConn`` that the same
``CompanionService.handle`` serves as a LAN connection, on channel ``companion-relay``: the Noise
handshake, the phone's keys and every permission check are the PC's, never the relay's.

Off unless the PoC developer flag is on and a relay address is set. In the PoC the relay runs on
the person's own network; ``ws://`` only, since everything inside is Noise ciphertext anyway.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import secrets
import threading
import time
from typing import Any, Callable

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from . import relay as R
from . import ws
from .listener import DEADLINE, IDLE_SECONDS, MAX_AUTHENTICATED, PRE_AUTH, Closed

RECHECK = 5.0
BACKOFF = (1.0, 2.0, 5.0, 15.0, 30.0)


def decode_server(data: bytes) -> tuple[ws.Frame, int] | None:
    """One frame as a server sends it (unmasked, FIN set), or None if it isn't all there."""
    if len(data) < 2:
        return None
    b0, b1 = data[0], data[1]
    if b0 & 0x70 or not b0 & 0x80 or b1 & 0x80:
        raise ws.WsError("not a server frame this link accepts")
    n, at = b1 & 0x7F, 2
    if n == 126:
        if len(data) < 4:
            return None
        n, at = int.from_bytes(data[2:4], "big"), 4
    elif n == 127:
        if len(data) < 10:
            return None
        n, at = int.from_bytes(data[2:10], "big"), 10
    if n > ws.MAX_PAYLOAD:
        raise ws.WsError("message too large")
    if len(data) < at + n:
        return None
    return ws.Frame(b0 & 0x0F, data[at:at + n]), at + n


class RelayConn:
    """One phone through the relay, shaped like listener.Conn for CompanionService.handle."""

    def __init__(self, link: RelayLink, channel: int):
        self.link, self.channel = link, channel
        self.inbox: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=64)
        self.is_authenticated = False
        self.opened = time.monotonic()
        self.peer = f"relay:{channel}"

    def authenticated(self) -> None:
        if self.is_authenticated:
            return
        if sum(1 for c in self.link.conns.values() if c.is_authenticated) >= MAX_AUTHENTICATED:
            raise Closed("too many phones connected")
        self.is_authenticated = True

    async def recv(self, timeout: float | None = None) -> bytes:
        if timeout is None:
            timeout = IDLE_SECONDS if self.is_authenticated else DEADLINE
        if not self.is_authenticated:
            timeout = min(timeout, max(0.0, self.opened + PRE_AUTH - time.monotonic()))
        try:
            got = await asyncio.wait_for(self.inbox.get(), timeout)
        except TimeoutError:
            raise Closed("timed out") from None
        if got is None:
            raise Closed("phone left")
        return got

    async def send(self, payload: bytes) -> None:
        await self.link.send(R.pc_frame(R.DATA, self.channel, payload))


class RelayLink:
    def __init__(self, handler: Callable[[Any, str], Any], relay_key: bytes, host: str, port: int,
                 phones: Callable[[], list[bytes]], enabled: Callable[[], bool] = lambda: True):
        self.handler, self.host, self.port = handler, host, port
        self.key = Ed25519PrivateKey.from_private_bytes(relay_key)
        self.public = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        self.routing_id = R.routing_id(self.public)
        self.phones, self.enabled = phones, enabled
        self.conns: dict[int, RelayConn] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self.connected = False
        self.loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stopping: asyncio.Event | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._ready = threading.Event()

    # ---- running, like the listener: one thread, one event loop

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="companion-relay-link", daemon=True)
            self._thread.start()
            self._ready.wait(10)

    def stop(self) -> None:
        if self.loop is not None and self._stopping is not None:
            self.loop.call_soon_threadsafe(self._stopping.set)
        if self._thread is not None:
            self._thread.join(10)
        self._thread = self.loop = None

    def _run(self) -> None:
        self.loop = asyncio.new_event_loop()
        try:
            self.loop.run_until_complete(self._main())
        finally:
            self.loop.close()

    async def _main(self) -> None:
        self._stopping = asyncio.Event()
        self._ready.set()
        attempt = 0
        while not self._stopping.is_set():
            if self.enabled():
                with contextlib.suppress(Exception):
                    await self._session()
                    attempt = 0
                self.connected = False
                self._close_all()
            wait = BACKOFF[min(attempt, len(BACKOFF) - 1)]
            attempt += 1
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stopping.wait(), wait)
        rest = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        for task in rest:
            task.cancel()
        if rest:
            await asyncio.wait(rest, timeout=2)

    # ---- one connection to the relay

    async def send(self, payload: bytes) -> None:
        if self._writer is None:
            raise Closed("not connected to the relay")
        self._writer.write(ws.client_frame(ws.OP_BINARY, payload, mask=secrets.token_bytes(4)))
        await asyncio.wait_for(self._writer.drain(), DEADLINE)

    def _phone_list(self) -> list[str]:
        try:
            return sorted({hashlib.sha256(k).hexdigest() for k in self.phones()})
        except Exception:  # noqa: BLE001 - can't tell: let nobody in  # silent-ok: failing closed lets no phone in
            return []

    async def _session(self) -> None:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(self.host, self.port), DEADLINE)
        self._writer = writer
        try:
            key = base64.b64encode(secrets.token_bytes(16)).decode()
            writer.write((f"GET {R.PATH} HTTP/1.1\r\nHost: {self.host}:{self.port}\r\nConnection: Upgrade\r\n"
                          f"Upgrade: websocket\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {key}\r\n\r\n").encode())
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), DEADLINE)
            if not head.startswith(b"HTTP/1.1 101 "):
                raise Closed("the relay refused the upgrade")
            buffer = b""

            async def frame(timeout: float) -> bytes:
                nonlocal buffer
                while True:
                    got = decode_server(buffer)
                    if got is not None:
                        f, used = got
                        buffer = buffer[used:]
                        if f.opcode == ws.OP_CLOSE:
                            raise Closed("relay closed")
                        if f.opcode == ws.OP_BINARY:
                            return f.payload
                        continue
                    chunk = await asyncio.wait_for(reader.read(65536), timeout)
                    if not chunk:
                        raise Closed("relay closed")
                    buffer += chunk

            challenge = R.unb64(json.loads(await frame(DEADLINE))["c"], 32)
            listed = self._phone_list()
            await self.send(json.dumps({"role": "pc", "key": R.b64(self.public),
                                        "sig": R.b64(self.key.sign(b"kfrelay:pc|" + challenge)),
                                        "phones": listed}).encode())
            if json.loads(await frame(DEADLINE)).get("t") != "ready":
                raise Closed("the relay refused this PC")
            self.connected = True
            assert self._stopping is not None
            checked = time.monotonic()
            while not self._stopping.is_set() and self.enabled():
                try:
                    data: bytes | None = await frame(RECHECK)
                except TimeoutError:
                    data = None
                # The phone list is checked every RECHECK seconds even while phones keep the link busy,
                # so a removed phone is dropped at the relay too (the PC refuses it either way).
                if data is None or time.monotonic() - checked >= RECHECK:
                    checked = time.monotonic()
                    now = self._phone_list()
                    if now != listed:
                        listed = now
                        await self.send(R.pc_frame(R.PHONES, 0, json.dumps({"phones": listed}).encode()))
                if data is not None:
                    await self._dispatch(data)
        finally:
            self._writer = None
            with contextlib.suppress(Exception):
                writer.close()

    async def _dispatch(self, data: bytes) -> None:
        if len(data) < 9:
            raise Closed("bad frame from the relay")
        kind, channel, payload = data[0], int.from_bytes(data[1:9], "big"), data[9:]
        if kind == R.OPEN:
            if channel in self.conns or len(self.conns) >= 2 * MAX_AUTHENTICATED:
                await self.send(R.pc_frame(R.CLOSE, channel))
                return
            conn = RelayConn(self, channel)
            self.conns[channel] = conn
            task = asyncio.get_running_loop().create_task(self._serve(conn))
            self._tasks.add(task)  # held, so it isn't collected while it runs
            task.add_done_callback(self._tasks.discard)
        elif kind == R.DATA:
            target = self.conns.get(channel)
            if target is not None:
                try:
                    target.inbox.put_nowait(payload)
                except asyncio.QueueFull:  # a phone flooding the PC is dropped
                    await self._end(target)
        elif kind == R.CLOSE:
            gone = self.conns.pop(channel, None)
            if gone is not None:
                with contextlib.suppress(asyncio.QueueFull):
                    gone.inbox.put_nowait(None)

    async def _serve(self, conn: RelayConn) -> None:
        try:
            await self.handler(conn, "companion-relay")
        except Exception:  # noqa: BLE001, S110 - one phone's failure never stops the link  # silent-ok: that phone's connection just closes
            pass
        finally:
            await self._end(conn)

    async def _end(self, conn: RelayConn) -> None:
        if self.conns.pop(conn.channel, None) is not None:
            with contextlib.suppress(Exception):
                await self.send(R.pc_frame(R.CLOSE, conn.channel))
        with contextlib.suppress(asyncio.QueueFull):
            conn.inbox.put_nowait(None)

    def _close_all(self) -> None:
        for conn in list(self.conns.values()):
            with contextlib.suppress(asyncio.QueueFull):
                conn.inbox.put_nowait(None)
        self.conns.clear()
