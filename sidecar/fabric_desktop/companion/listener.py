"""The companion listener (MC-003; security design T1, T14, T15, T22).

Off unless the PoC developer flag is on (the engine decides; nothing here reads settings). When it
runs, it binds each address netprofile.snapshot() gives, explicitly, on one port, and never
0.0.0.0 or ::. Every few seconds it asks again; when the answer changes (another network, a
profile switched to Public, an address gone) it closes every connection and binds the new set, or
nothing.

Before a phone has finished its Noise handshake it gets very little:
- one asyncio event loop on one thread serves every connection: no thread per connection;
- the upgrade must arrive within DEADLINE seconds and fit in ws.MAX_HEADER bytes, then the first
  message within DEADLINE seconds, and the handshake must finish within PRE_AUTH seconds;
- at most PER_IP new connections a minute from one address, and at most MAX_UNAUTHENTICATED
  connections not yet authenticated at once, across all addresses;
- at most MAX_AUTHENTICATED authenticated connections at once.

What a connection does is up to ``handler(conn)``, a coroutine that runs the handshake and calls
``conn.authenticated()`` once it has. A handler that returns or fails closes the connection.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import threading
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

from . import ws
from .netprofile import Address

DEADLINE = 5.0
PRE_AUTH = 30.0
PER_IP = 5
MAX_UNAUTHENTICATED = 32
MAX_AUTHENTICATED = 16
RECHECK_SECONDS = 5.0
IDLE_SECONDS = 120.0


class Closed(Exception):
    """The connection ended."""


class Conn:
    def __init__(self, listener: Listener, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, peer: str):
        self.listener, self.reader, self.writer, self.peer = listener, reader, writer, peer
        self.is_authenticated = False
        self._buffer = b""
        self.opened = time.monotonic()

    def authenticated(self) -> None:
        """The handler finished its handshake. Refused when the authenticated cap is reached."""
        if self.is_authenticated:
            return
        if self.listener.authenticated_count >= MAX_AUTHENTICATED:
            raise Closed("too many phones connected")
        self.is_authenticated = True
        self.listener._unauthenticated.discard(self)
        self.listener._authenticated.add(self)

    async def recv(self, timeout: float | None = None) -> bytes:
        """The next binary message. Answers pings; a close frame or bad frame ends the connection."""
        if timeout is None:
            timeout = IDLE_SECONDS if self.is_authenticated else DEADLINE
        if not self.is_authenticated:
            timeout = min(timeout, max(0.0, self.opened + PRE_AUTH - time.monotonic()))
        try:
            return await asyncio.wait_for(self._recv(), timeout)
        except TimeoutError:
            raise Closed("timed out") from None

    async def _recv(self) -> bytes:
        while True:
            try:
                got = ws.decode(self._buffer)
            except ws.WsError as exc:
                raise Closed(str(exc)) from None
            if got is None:
                chunk = await self.reader.read(65536)
                if not chunk:
                    raise Closed("peer closed")
                self._buffer += chunk
                continue
            frame, used = got
            self._buffer = self._buffer[used:]
            if frame.opcode == ws.OP_PING:
                await self._write(ws.encode(ws.OP_PONG, frame.payload))
            elif frame.opcode == ws.OP_PONG:
                continue
            elif frame.opcode == ws.OP_CLOSE:
                with contextlib.suppress(Exception):
                    await self._write(ws.encode(ws.OP_CLOSE, b""))
                raise Closed("peer closed")
            else:
                return frame.payload

    async def send(self, payload: bytes) -> None:
        await self._write(ws.encode(ws.OP_BINARY, payload))

    async def _write(self, data: bytes) -> None:
        self.writer.write(data)
        await asyncio.wait_for(self.writer.drain(), DEADLINE)

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.writer.close()


Handler = Callable[[Conn], Awaitable[None]]


def bindable(ip: str, allow_loopback: bool = False) -> bool:
    """Never a wildcard; never a public address; loopback only for tests."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if addr.is_unspecified or addr.is_multicast or (addr.is_loopback and not allow_loopback):
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.is_link_local:
        return False  # needs a scope id; the phone reaches the PC on its IPv4 or ULA address instead
    return addr.is_private or (allow_loopback and addr.is_loopback) or addr in ipaddress.ip_network("100.64.0.0/10")


class Listener:
    def __init__(self, handler: Handler, addresses: Callable[[], list[Address]], port: int = 0,
                 recheck: float = RECHECK_SECONDS, allow_loopback: bool = False,
                 clock: Callable[[], float] = time.monotonic):
        self.handler, self.addresses, self.port = handler, addresses, port
        self.recheck, self.allow_loopback, self.clock = recheck, allow_loopback, clock
        self.loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._servers: list[asyncio.Server] = []
        self._bound: list[Address] = []
        self._unauthenticated: set[Conn] = set()
        self._authenticated: set[Conn] = set()
        self._attempts: dict[str, deque[float]] = {}
        self._stopping: asyncio.Event | None = None
        self._ready = threading.Event()

    # ---- state, for the settings page and tests

    @property
    def bound(self) -> list[str]:
        return [a.ip for a in self._bound]

    @property
    def authenticated_count(self) -> int:
        return len(self._authenticated)

    @property
    def unauthenticated_count(self) -> int:
        return len(self._unauthenticated)

    # ---- running

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="companion-listener", daemon=True)
        self._thread.start()
        self._ready.wait(10)

    def stop(self) -> None:
        loop, thread = self.loop, self._thread
        if loop is None or thread is None:
            return
        if self._stopping is not None:
            loop.call_soon_threadsafe(self._stopping.set)
        thread.join(10)
        self._thread, self.loop = None, None

    def disconnect_all(self) -> None:
        """Emergency disconnect: close every connection now; the listener keeps running."""
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self._close_connections)

    def _run(self) -> None:
        self.loop = asyncio.new_event_loop()
        try:
            self.loop.run_until_complete(self._main())
        finally:
            self.loop.close()

    async def _main(self) -> None:
        self._stopping = asyncio.Event()
        await self._rebind(self._wanted())
        self._ready.set()
        while not self._stopping.is_set():
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stopping.wait(), self.recheck)
            if self._stopping.is_set():
                break
            wanted = self._wanted()
            if wanted != self._bound:
                await self._rebind(wanted)
        await self._unbind()
        # Handlers still waiting (on the person's answer, on a command) end with the listener.
        rest = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        for task in rest:
            task.cancel()
        if rest:
            await asyncio.wait(rest, timeout=2)

    def _wanted(self) -> list[Address]:
        try:
            got = self.addresses()
        except Exception:  # noqa: BLE001 - can't tell: bind nothing  # silent-ok: failing closed binds no address
            return []
        return sorted(a for a in got if bindable(a.ip, self.allow_loopback))

    async def _unbind(self) -> None:
        for server in self._servers:
            server.close()
        self._close_connections()
        for server in self._servers:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(server.wait_closed(), 2)
        self._servers, self._bound = [], []

    async def _rebind(self, wanted: list[Address]) -> None:
        await self._unbind()
        for a in wanted:
            try:
                server = await asyncio.start_server(self._accept, a.ip, self.port, limit=ws.MAX_HEADER + 64)
            except OSError:
                continue  # the address went away between asking and binding; the next check sees it
            if self.port == 0:
                self.port = server.sockets[0].getsockname()[1]
            self._servers.append(server)
            self._bound.append(a)

    def _close_connections(self) -> None:
        for conn in list(self._unauthenticated | self._authenticated):
            conn.close()
        self._unauthenticated.clear()
        self._authenticated.clear()

    def _allow(self, ip: str) -> bool:
        now = self.clock()
        recent = self._attempts.setdefault(ip, deque())
        while recent and now - recent[0] > 60:
            recent.popleft()
        if len(recent) >= PER_IP:
            return False
        recent.append(now)
        if len(self._attempts) > 1024:  # forget quiet addresses so the table stays small
            for old in [k for k, v in self._attempts.items() if not v]:
                del self._attempts[old]
        return True

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = str((writer.get_extra_info("peername") or ("?",))[0])
        if not self._allow(peer) or len(self._unauthenticated) >= MAX_UNAUTHENTICATED:
            writer.close()
            return
        conn = Conn(self, reader, writer, peer)
        self._unauthenticated.add(conn)
        try:
            try:
                head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), DEADLINE)
                accept = ws.parse_upgrade(head)
            except (TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ws.WsError):
                with contextlib.suppress(Exception):
                    writer.write(ws.REFUSED)
                return
            writer.write(ws.accept_response(accept))
            await asyncio.wait_for(writer.drain(), DEADLINE)
            conn.opened = time.monotonic()
            await self.handler(conn)
        except Exception:  # noqa: BLE001, S110 - one connection's failure never stops the listener  # silent-ok: the connection just closes
            pass
        finally:
            self._unauthenticated.discard(conn)
            self._authenticated.discard(conn)
            conn.close()


def run_in(listener: Listener, coro: Awaitable[Any]) -> Any:
    """Run a coroutine on the listener's loop from another thread (for the engine and tests)."""
    assert listener.loop is not None
    return asyncio.run_coroutine_threadsafe(coro, listener.loop).result(10)  # type: ignore[arg-type]
