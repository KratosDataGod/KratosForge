"""A blind relay for the mobile companion (MC-008; MC-ADR-007; security design T5, T14).

The PoC runs it on the person's own PC or network (``python -m fabric_desktop.companion.relay
--host 192.168.1.20 --port 51516``); who hosts one for use away from home is still the person's
decision. It forwards bytes between a PC and that PC's paired phones and does nothing else: it has
no command, no API besides connect and forward, runs nothing and stores nothing but counters. The
bytes it forwards are Noise messages, so it can drop, delay or count them but never read, change
or replay them (the PC and phone would notice). What it knows: each PC's routing id (a hash of the
PC's relay key), which phone key hashes the PC lets in, connection times and byte counts. It never
logs a frame.

On path ``/v1/relay``, one WebSocket per PC and per phone. The relay speaks first:

    relay -> any    {"t": "challenge", "c": <32 random bytes, b64url>}
    pc    -> relay  {"role": "pc", "key": <Ed25519 public key>, "sig": Ed25519(b"kfrelay:pc|" + c),
                     "phones": [<hex sha256 of each paired phone's monitor key>, ...]}
    phone -> relay  {"role": "phone", "pc": <routing id>, "key": <P-256 monitor key, 65 bytes>,
                     "sig": ECDSA-SHA256(b"kfrelay:phone|" + routing id + b"|" + c)}
    relay -> any    {"t": "ready", "id": <routing id>}  or  {"t": "error", "code": ...} and close

A routing id is the hex SHA-256 of the PC's Ed25519 public key. A phone is let in only while its
PC is connected and its key hash is on that PC's list. After ``ready`` a phone's frames are its
Noise messages, both ways. The PC's frames carry a 1-byte type and an 8-byte channel id first:

    0 data   payload is one Noise message for or from that phone
    1 open   relay -> PC: a phone connected; payload is its key hash (32 bytes)
    2 close  either way: that phone's connection ended, or the PC drops it
    3 phones PC -> relay: a new list (JSON, as in the hello); phones no longer on it are dropped

Limits before a peer has signed in: 5 s to upgrade and 5 s for the hello, 8 KB of headers, at
most MAX_UNAUTHENTICATED at once and PER_IP new connections a minute from one address. After:
at most MAX_PHONES per PC, PER_KEY connections a minute per phone key (behind a relay every phone
can share one address), frames of at most MAX_FRAME, and IDLE seconds without a frame ends one.
A frame longer than MAX_FRAME is refused from its header, before its body is read. Frames from the
PC for a phone wait in that phone's own queue (PHONE_QUEUE frames), so a slow phone never holds up
the others; a phone that falls further behind is dropped.

Hosting (the PoC): run it on a private address on your own network. The command line refuses every
address and public ones, because the PoC relay has no TLS. An organization-hosted relay on the
internet waits for wss and the hosting guide in MC-201.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import hashlib
import json
import secrets
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import ws

PATH = "/v1/relay"
DEADLINE = 5.0
IDLE = 300.0
PER_IP = 30
PER_KEY = 10
MAX_UNAUTHENTICATED = 64
MAX_PCS = 1000
MAX_PHONES = 16
MAX_LIST = 64
MAX_FRAME = 65535 + 9
PHONE_QUEUE = 64  # frames waiting for one phone; a phone that falls further behind is dropped
DATA, OPEN, CLOSE, PHONES = 0, 1, 2, 3


class Refused(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64(text: Any, size: int | None = None) -> bytes:
    if not isinstance(text, str) or len(text) > 200 or not text.isascii():
        raise Refused("invalid")
    try:
        out = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError):
        raise Refused("invalid") from None
    if size is not None and len(out) != size:
        raise Refused("invalid")
    return out


def routing_id(pc_key: bytes) -> str:
    return hashlib.sha256(pc_key).hexdigest()


def phone_hash(phone_key: bytes) -> str:
    return hashlib.sha256(phone_key).hexdigest()


def pc_frame(kind: int, channel: int, payload: bytes = b"") -> bytes:
    return bytes([kind]) + channel.to_bytes(8, "big") + payload


def _phones(value: Any) -> set[str]:
    if not isinstance(value, list) or len(value) > MAX_LIST:
        raise Refused("invalid")
    out = set()
    for h in value:
        if not isinstance(h, str) or len(h) != 64 or any(c not in "0123456789abcdef" for c in h):
            raise Refused("invalid")
        out.add(h)
    return out


class Peer:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.reader, self.writer = reader, writer
        self.buffer = b""
        self.sent = self.received = 0

    async def recv(self, timeout: float) -> bytes:
        async def one() -> bytes:
            while True:
                sized = ws.frame_size(self.buffer[:10])
                if sized is not None and sized[1] > MAX_FRAME:
                    raise Refused("too_large")  # refused from its header, before its body is read
                got = ws.decode(self.buffer)
                if got is None:
                    chunk = await self.reader.read(65536)
                    if not chunk:
                        raise Refused("closed")
                    self.buffer += chunk
                    continue
                frame, used = got
                self.buffer = self.buffer[used:]
                if frame.opcode == ws.OP_PING:
                    await self.send(frame.payload, ws.OP_PONG)
                elif frame.opcode == ws.OP_CLOSE:
                    raise Refused("closed")
                elif frame.opcode == ws.OP_BINARY:
                    if len(frame.payload) > MAX_FRAME:
                        raise Refused("too_large")
                    self.received += len(frame.payload)
                    return frame.payload
        try:
            return await asyncio.wait_for(one(), timeout)
        except TimeoutError:
            raise Refused("timeout") from None
        except ws.WsError:
            raise Refused("invalid") from None

    async def send(self, payload: bytes, opcode: int = ws.OP_BINARY) -> None:
        self.writer.write(ws.encode(opcode, payload))
        self.sent += len(payload)
        await asyncio.wait_for(self.writer.drain(), DEADLINE)

    async def send_json(self, value: dict[str, Any]) -> None:
        await self.send(json.dumps(value, separators=(",", ":")).encode())

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.writer.close()

    def abort(self) -> None:
        """Close now, dropping what is still unsent: close() waits for a slow peer to read it all."""
        with contextlib.suppress(Exception):
            self.writer.transport.abort()


@dataclass
class PC:
    id: str
    peer: Peer
    phones: set[str]
    channels: dict[int, Phone] = field(default_factory=dict)


@dataclass
class Phone:
    channel: int
    key_hash: str
    peer: Peer
    pc: PC
    outbox: asyncio.Queue[bytes] = field(default_factory=lambda: asyncio.Queue(PHONE_QUEUE))

    def deliver(self, payload: bytes) -> None:
        """Queue a frame from the PC for this phone without waiting on it: a slow phone never holds
        up the PC's other phones. One that falls PHONE_QUEUE frames behind is dropped."""
        try:
            self.outbox.put_nowait(payload)
        except asyncio.QueueFull:
            self.peer.abort()

    async def pump(self) -> None:
        try:
            while True:
                await self.peer.send(await self.outbox.get())
        except Exception:  # noqa: BLE001 - a phone that can't be written to is closed  # silent-ok: its reader then ends
            self.peer.abort()


class Relay:
    def __init__(self, clock: Any = time.monotonic):
        self.clock = clock
        self.pcs: dict[str, PC] = {}
        self._unauthenticated = 0
        self._ips: dict[str, deque[float]] = {}
        self._keys: dict[str, deque[float]] = {}
        self._next_channel = 1
        self.stats = {"pcs": 0, "phones": 0, "refused": 0, "bytes": 0}  # counts only: never a frame

    def _rate(self, table: dict[str, deque[float]], key: str, limit: int) -> bool:
        now = self.clock()
        recent = table.setdefault(key, deque())
        while recent and now - recent[0] > 60:
            recent.popleft()
        if len(recent) >= limit:
            return False
        recent.append(now)
        if len(table) > 4096:
            for k in [k for k, v in table.items() if not v]:
                del table[k]
        return True

    async def serve(self, host: str, port: int) -> asyncio.Server:
        return await asyncio.start_server(self.accept, host, port, limit=ws.MAX_HEADER + 64)

    async def accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        ip = str((writer.get_extra_info("peername") or ("?",))[0])
        if not self._rate(self._ips, ip, PER_IP) or self._unauthenticated >= MAX_UNAUTHENTICATED:
            self.stats["refused"] += 1
            writer.close()
            return
        peer = Peer(reader, writer)
        self._unauthenticated += 1
        counted = True
        try:
            try:
                head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), DEADLINE)
                accept = ws.parse_upgrade(head, PATH)
            except (TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ws.WsError):
                with contextlib.suppress(Exception):
                    writer.write(ws.REFUSED)
                return
            writer.write(ws.accept_response(accept))
            await asyncio.wait_for(writer.drain(), DEADLINE)
            challenge = secrets.token_bytes(32)
            await peer.send_json({"t": "challenge", "c": b64(challenge)})
            hello = self._json(await peer.recv(DEADLINE))
            self._unauthenticated -= 1
            counted = False
            if hello.get("role") == "pc":
                await self._pc(peer, hello, challenge)
            elif hello.get("role") == "phone":
                await self._phone(peer, hello, challenge)
            else:
                raise Refused("invalid")
        except Refused as exc:
            self.stats["refused"] += 1
            with contextlib.suppress(Exception):
                await peer.send_json({"t": "error", "code": exc.code})
        except Exception:  # noqa: BLE001, S110 - one connection's failure never stops the relay  # silent-ok: the connection just closes
            pass
        finally:
            if counted:
                self._unauthenticated -= 1
            self.stats["bytes"] += peer.sent + peer.received
            peer.close()

    @staticmethod
    def _json(raw: bytes) -> dict[str, Any]:
        try:
            value = json.loads(raw.decode("utf-8")) if len(raw) <= 8192 else None
        except (UnicodeDecodeError, ValueError):
            value = None
        if not isinstance(value, dict):
            raise Refused("invalid")
        return value

    async def _pc(self, peer: Peer, hello: dict[str, Any], challenge: bytes) -> None:
        key = unb64(hello.get("key"), 32)
        try:
            Ed25519PublicKey.from_public_bytes(key).verify(unb64(hello.get("sig")), b"kfrelay:pc|" + challenge)
        except (InvalidSignature, ValueError):
            raise Refused("bad_signature") from None
        phones = _phones(hello.get("phones", []))
        rid = routing_id(key)
        if rid not in self.pcs and len(self.pcs) >= MAX_PCS:
            raise Refused("busy")
        old = self.pcs.get(rid)
        if old is not None:  # the same PC again (it reconnected): the newer connection wins
            self._drop_pc(old)
        pc = PC(rid, peer, phones)
        self.pcs[rid] = pc
        self.stats["pcs"] += 1
        try:
            await peer.send_json({"t": "ready", "id": rid})
            while True:
                frame = await peer.recv(IDLE)
                if len(frame) < 9:
                    raise Refused("invalid")
                kind, channel, payload = frame[0], int.from_bytes(frame[1:9], "big"), frame[9:]
                if kind == DATA:
                    phone = pc.channels.get(channel)
                    if phone is not None:
                        phone.deliver(payload)
                elif kind == CLOSE:
                    phone = pc.channels.pop(channel, None)
                    if phone is not None:
                        phone.peer.close()
                elif kind == PHONES:
                    pc.phones = _phones(self._json(payload).get("phones", []))
                    for ch, phone in list(pc.channels.items()):
                        if phone.key_hash not in pc.phones:
                            pc.channels.pop(ch, None)
                            phone.peer.close()
                else:
                    raise Refused("invalid")
        finally:
            if self.pcs.get(rid) is pc:
                self._drop_pc(pc)

    def _drop_pc(self, pc: PC) -> None:
        self.pcs.pop(pc.id, None)
        for phone in list(pc.channels.values()):
            phone.peer.close()
        pc.channels.clear()
        pc.peer.close()

    async def _phone(self, peer: Peer, hello: dict[str, Any], challenge: bytes) -> None:
        rid = hello.get("pc")
        key = unb64(hello.get("key"), 65)
        if not isinstance(rid, str) or len(rid) != 64:
            raise Refused("invalid")
        try:
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key).verify(
                unb64(hello.get("sig")), b"kfrelay:phone|" + rid.encode("ascii") + b"|" + challenge, ec.ECDSA(hashes.SHA256()))
        except (InvalidSignature, ValueError):
            raise Refused("bad_signature") from None
        kh = phone_hash(key)
        if not self._rate(self._keys, kh, PER_KEY):
            raise Refused("rate_limited")
        pc = self.pcs.get(rid)
        if pc is None:
            raise Refused("pc_offline")
        if kh not in pc.phones:
            raise Refused("unknown_phone")
        if len(pc.channels) >= MAX_PHONES:
            raise Refused("busy")
        channel = self._next_channel
        self._next_channel += 1
        phone = Phone(channel, kh, peer, pc)
        pc.channels[channel] = phone
        self.stats["phones"] += 1
        pump: asyncio.Task[None] | None = None
        try:
            await pc.peer.send(pc_frame(OPEN, channel, bytes.fromhex(kh)))
            await peer.send_json({"t": "ready", "id": rid})
            pump = asyncio.ensure_future(phone.pump())
            while True:
                payload = await peer.recv(IDLE)
                if pc.channels.get(channel) is not phone:
                    raise Refused("closed")
                await pc.peer.send(pc_frame(DATA, channel, payload))
        finally:
            if pump is not None:
                pump.cancel()
            if pc.channels.pop(channel, None) is not None:
                with contextlib.suppress(Exception):
                    await pc.peer.send(pc_frame(CLOSE, channel))


def host_problem(host: str) -> str:
    """Why the PoC relay won't listen on ``host``, or "" when it may: one private (LAN) address only.
    Python counts CGNAT (100.64.0.0/10, which Tailscale uses) as not private, so it is refused too."""
    import ipaddress
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "give an IP address, not a name"
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped  # older 3.12 patches judge ::ffff:a.b.c.d by its IPv6 form
    if ip.is_unspecified:
        return "give the one address to listen on; the PoC never listens on every address"
    if not ip.is_private:
        return ("the PoC relay listens only on a private (LAN) address: it has no TLS yet. "
                "An internet-facing relay waits for wss (MC-201)")
    return ""


def main() -> None:  # pragma: no cover - a command line for the PoC
    parser = argparse.ArgumentParser(description="KratosForge companion relay (PoC): forwards ciphertext only.")
    parser.add_argument("--host", required=True, help="one private address to listen on, never 0.0.0.0 in the PoC")
    parser.add_argument("--port", type=int, default=51516)
    args = parser.parse_args()
    problem = host_problem(args.host)
    if problem:
        parser.error(problem)

    async def run() -> None:
        relay = Relay()
        server = await relay.serve(args.host, args.port)
        print(f"relay listening on {args.host}:{args.port}{PATH}")
        async with server:
            while True:
                await asyncio.sleep(60)
                print(f"pcs={len(relay.pcs)} " + " ".join(f"{k}={v}" for k, v in relay.stats.items()))

    asyncio.run(run())


if __name__ == "__main__":  # pragma: no cover
    main()
