"""The companion on the PC, put together (MC-005/MC-006 wiring): keys, pairing, the listener's
handler and each phone's channel.

What a phone sends first on a new connection says what it wants:

    b"P" + len(1) + pairing request id + Noise XXpsk3 message 1      pair (from the QR code)
    b"K" + len(1) + device id + Noise KK message 1                   reconnect a paired phone

After the handshake every message is Noise ciphertext. Pairing: once the person allows the phone
on the PC, it is stored as a client (store.add_companion) and the phone is told its device id and
grant, encrypted; it then reconnects with KK. A refused, expired or removed phone is told nothing
more and the connection closes.

Keys: the PC's Noise key (X25519) and relay key (Ed25519), kept in ``<data>/companion-keys.bin``
(directly in the data folder, where the AppContainer's DPAPI folder checks look), encrypted with DPAPI for this Windows account. Where DPAPI isn't there (not Windows) there are no
keys and nothing starts: it fails closed. Tests hand keys in.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

from ..integrations.store import COMPANION, IntegrationStore
from . import noise, pairing
from .capabilities import companion_registry
from .channel import Commands, CompanionChannel
from .listener import Closed, Conn

PAIRING_DAYS = 90
PURPOSE = b"KratosForge companion keys v1"
GRANTS = {"monitor": ["READ_METADATA"], "monitor_and_run": ["READ_METADATA", "RUN_SAVED_ITEMS"]}
DECISION_POLL = 0.25


def keys_path(root: Path) -> Path:
    """Where the sealed keys live: directly in the data folder, never in a subfolder (the
    AppContainer's DPAPI folder checks cover the data folder itself)."""
    return Path(root) / "companion-keys.bin"


def load_keys(root: Path) -> tuple[noise.KeyPair, bytes] | None:
    """The PC's Noise key pair and Ed25519 relay key (private bytes), made on first use. None
    where they can't be kept safely."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

    from .. import dpapi
    if not dpapi.available():
        return None
    path = keys_path(root)
    try:
        raw = json.loads(dpapi.unprotect(path.read_bytes(), PURPOSE))
        return noise.KeyPair.from_private(bytes.fromhex(raw["noise"])), bytes.fromhex(raw["relay"])
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError):
        return None  # damaged or another account's: don't replace it silently; pairing again needs a reset
    pair = noise.KeyPair.generate()
    relay = Ed25519PrivateKey.generate().private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dpapi.protect(json.dumps({"noise": pair.private.hex(), "relay": relay.hex()}).encode(), PURPOSE))
    return pair, relay


def _framed(message: bytes) -> tuple[bytes, str, bytes]:
    if len(message) < 3 or message[:1] not in (b"P", b"K"):
        raise Closed("not a companion hello")
    n = message[1]
    name = message[2:2 + n]
    if len(name) != n or not name.isascii():
        raise Closed("not a companion hello")
    return message[:1], name.decode("ascii"), message[2 + n:]


class CompanionService:
    def __init__(self, service: Any, store: IntegrationStore, keys: tuple[noise.KeyPair, bytes],
                 companion_on: Callable[[], bool], clock: Callable[[], float] = time.time,
                 audit: Callable[..., Any] | None = None):
        self.service, self.store, self.clock = service, store, clock
        self.pc, self.relay_key = keys
        self.companion_on = companion_on
        self.pairings = pairing.Pairings(self.pc, clock)
        self.registry = companion_registry(store, companion_on, audit)
        self.commands = Commands()
        self._paired: dict[str, dict[str, Any]] = {}  # pairing request id -> the stored client
        # Each connected phone's handler task and its loop (the listener's or the relay link's), so the
        # page can end a removed phone's connection now.
        self._live: dict[str, set[tuple[asyncio.AbstractEventLoop, asyncio.Task[Any]]]] = {}
        self._lock = threading.Lock()

    # ---- on the PC (the Mobile companion page)

    def pair(self, addresses: list[str]) -> dict[str, Any]:
        if not self.companion_on():
            raise PermissionError("Turn phones on first.")
        return self.pairings.new(addresses)

    def decide(self, request_id: str, approve: bool, grant: str = "monitor") -> dict[str, Any] | None:
        device = self.pairings.decide(request_id, approve, grant)
        if device is None:
            return None
        keys = {"monitor": pairing.b64(device["monitor_key"]), "operational": pairing.b64(device["operational_key"]),
                "noise": pairing.b64(device["noise_key"]), "platform": device["platform"]}
        client = self.store.add_companion(device["name"], keys, GRANTS[grant], self.clock() + PAIRING_DAYS * 86400)
        with self._lock:
            self._paired[request_id] = client
        return client

    def phones(self) -> list[dict[str, Any]]:
        return [c for c in self.store.clients() if c["kind"] == COMPANION]

    def connected(self) -> set[str]:
        with self._lock:
            return {device for device, tasks in self._live.items() if tasks}

    def drop(self, device_id: str | None = None) -> None:
        """End one phone's connections (a removed phone), or every phone's."""
        with self._lock:
            tasks = [t for d, ts in self._live.items() if device_id is None or d == device_id for t in ts]
        for loop, task in tasks:
            with contextlib.suppress(RuntimeError):  # that loop has already stopped
                loop.call_soon_threadsafe(task.cancel)

    def _usable(self, device_id: str) -> dict[str, Any] | None:
        client = self.store.client(device_id)
        if (client is None or client["kind"] != COMPANION or client["revoked_at"]
                or not (client["expires_at"] and self.clock() < client["expires_at"])):
            return None
        return client

    # ---- the listener's handler

    async def handle(self, conn: Conn, path: str = "companion-lan") -> None:
        if not self.companion_on():
            return
        kind, name, first = _framed(await conn.recv())
        if kind == b"P":
            await self._pair(conn, name, first, path)
        else:
            await self._reconnect(conn, name, first, path)

    async def _pair(self, conn: Conn, request_id: str, first: bytes, path: str) -> None:
        try:
            await conn.send(self.pairings.first(request_id, first))
            self.pairings.third(request_id, await conn.recv())
        except pairing.PairingError:
            return
        conn.authenticated()  # it saw the QR code; the person still has to allow it
        session = self.pairings.session(request_id)
        if session is None:
            return
        give_up = time.monotonic() + pairing.REQUEST_SECONDS + 5
        while time.monotonic() < give_up:
            state = self.pairings.state(request_id)
            # "paired" is set a moment before the phone is stored (decide), so wait for both.
            with self._lock:
                stored = request_id in self._paired
            if state != "approval" and (state != "paired" or stored):
                break
            await asyncio.sleep(DECISION_POLL)
        with self._lock:
            client = self._paired.pop(request_id, None)
        if state != "paired" or client is None:
            return
        grant = "monitor_and_run" if "RUN_SAVED_ITEMS" in client["grants"] else "monitor"
        await conn.send(session.encrypt(json.dumps({"t": "paired", "device_id": client["id"], "grant": grant,
                                                    "expires_at": client["expires_at"]}).encode()))

    async def _reconnect(self, conn: Conn, device_id: str, first: bytes, path: str) -> None:
        client = self._usable(device_id)
        if client is None:
            return
        try:
            remote = pairing.unb64(client["device_keys"].get("noise"), 32)
            hs = noise.Handshake(noise.KK, False, self.pc, remote_static=remote,
                                 prologue=b"kfcompanion:1|" + device_id.encode("ascii"))
            hs.read(first)
            await conn.send(hs.write(b""))
        except (pairing.PairingError, noise.NoiseError):
            return
        assert hs.session is not None
        session = hs.session
        conn.authenticated()
        channel = CompanionChannel(self.registry, self.service, client, session.handshake_hash, path, self.commands)
        loop = asyncio.get_running_loop()
        me = (loop, asyncio.current_task())
        with self._lock:
            self._live.setdefault(device_id, set()).add(me)  # type: ignore[arg-type]
        try:
            while True:
                try:
                    request = session.decrypt(await conn.recv())
                except noise.NoiseError:
                    return
                if self._usable(device_id) is None:
                    return  # removed or ended while connected
                answer = await loop.run_in_executor(None, channel.handle, request)
                await conn.send(session.encrypt(answer))
        finally:
            with self._lock:
                live = self._live.get(device_id, set())
                live.discard(me)
                if not live:
                    self._live.pop(device_id, None)
