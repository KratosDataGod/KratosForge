"""Mutation tests for the companion listener (companion/listener.py, MC-003): its limits at their
real values, how long a connection may wait, what ends one, and how the listener starts and stops.
Real sockets on 127.0.0.1 only, or a connection's reader fed by hand."""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest

from fabric_desktop.companion import listener as lst
from fabric_desktop.companion import ws
from fabric_desktop.companion.netprofile import Address

from test_companion_listener import LOOP, echo, handshake, read_frame, read_until_closed, upgrade, wait_for  # noqa: E402


class _Writer:
    def __init__(self, peer: Any = ("10.0.0.1", 40000)) -> None:
        self.peer, self.written, self.closed = peer, b"", False

    def get_extra_info(self, name: str) -> Any:
        return self.peer if name == "peername" else None

    def write(self, data: bytes) -> None:
        self.written += data

    async def drain(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


def _idle() -> lst.Listener:
    return lst.Listener(echo, lambda: [], allow_loopback=True)


def _conn(authenticated: bool = False, age: float = 0.0) -> tuple[lst.Conn, asyncio.StreamReader, _Writer]:
    reader, writer = asyncio.StreamReader(), _Writer()
    conn = lst.Conn(_idle(), reader, writer, "10.0.0.1")  # type: ignore[arg-type]
    conn.opened = time.monotonic() - age
    if authenticated:
        conn.authenticated()
    return conn, reader, writer


def _later(reader: asyncio.StreamReader, data: bytes, delay: float) -> None:
    asyncio.get_running_loop().call_later(delay, reader.feed_data, data)


def test_the_limits_have_their_documented_values() -> None:
    assert (lst.DEADLINE, lst.PRE_AUTH, lst.PER_IP) == (5.0, 30.0, 5)
    assert (lst.MAX_UNAUTHENTICATED, lst.MAX_AUTHENTICATED) == (32, 16)
    assert (lst.RECHECK_SECONDS, lst.IDLE_SECONDS) == (5.0, 120.0)


def test_a_listener_asks_for_any_free_port_unless_given_one() -> None:
    li = _idle()
    assert li.port == 0 and li.recheck == 5.0 and li.bound == []


@pytest.fixture()
def addresses() -> list[Address]:
    return [LOOP]


@pytest.fixture()
def running(addresses: list[Address], monkeypatch: pytest.MonkeyPatch) -> Iterator[lst.Listener]:
    monkeypatch.setattr(lst, "PER_IP", 1000)
    li = lst.Listener(echo, lambda: list(addresses), recheck=0.1, allow_loopback=True)
    li.start()
    yield li
    li.stop()


def test_five_connections_a_minute_from_one_address() -> None:
    li = lst.Listener(echo, lambda: [LOOP], allow_loopback=True)
    li.start()
    try:
        socks = []
        for _ in range(5):
            s = handshake(li.port)
            socks.append(s)
        extra = socket.create_connection(("127.0.0.1", li.port), timeout=3)
        extra.sendall(upgrade())
        assert read_until_closed(extra) == b""
        for s in socks:
            s.close()
    finally:
        li.stop()


def test_thirty_two_connections_may_wait_to_sign_in(running: lst.Listener) -> None:
    held = [socket.create_connection(("127.0.0.1", running.port), timeout=3) for _ in range(31)]
    assert wait_for(lambda: running.unauthenticated_count == 31)
    last = handshake(running.port)
    assert running.unauthenticated_count == 32
    extra = socket.create_connection(("127.0.0.1", running.port), timeout=3)
    extra.sendall(upgrade())
    assert read_until_closed(extra) == b""
    for s in [*held, last]:
        s.close()


def test_sixteen_phones_may_be_signed_in(running: lst.Listener) -> None:
    phones = []
    for _ in range(16):
        s = handshake(running.port)
        s.sendall(ws.client_frame(ws.OP_BINARY, b"auth"))
        assert read_frame(s).payload == b"ok"
        phones.append(s)
    assert running.authenticated_count == 16
    extra = handshake(running.port)
    extra.sendall(ws.client_frame(ws.OP_BINARY, b"auth"))
    assert read_until_closed(extra) == b""
    for s in phones:
        s.close()


def test_an_upgrade_of_up_to_eight_kilobytes_is_read(running: lst.Listener) -> None:
    start = upgrade().decode()[:-4] + "\r\nX-Pad: "
    head = (start + "a" * (ws.MAX_HEADER - len(start) - 4) + "\r\n\r\n").encode()
    assert len(head) == 8192
    s = socket.create_connection(("127.0.0.1", running.port), timeout=3)
    s.sendall(head)
    s.settimeout(3)
    assert b" 101 " in s.recv(200)
    s.close()


def test_signing_in_marks_the_connection_once() -> None:
    async def go() -> None:
        conn, _, _ = _conn()
        assert conn.is_authenticated is False
        conn.authenticated()
        assert conn.is_authenticated is True
        assert conn.listener.authenticated_count == 1
        conn.authenticated()  # again: nothing changes
        assert conn.listener.authenticated_count == 1

    asyncio.run(go())


def test_before_signing_in_a_wait_ends_with_pre_auth() -> None:
    async def go() -> None:
        late, reader, _ = _conn(age=lst.PRE_AUTH + 5)
        _later(reader, ws.client_frame(ws.OP_BINARY, b"x"), 0.2)
        with pytest.raises(lst.Closed, match="timed out"):
            await late.recv(timeout=2)
        fresh, reader, _ = _conn()
        _later(reader, ws.client_frame(ws.OP_BINARY, b"y"), 0.2)
        assert await fresh.recv(timeout=2) == b"y"

    asyncio.run(go())


def test_a_signed_in_connection_isnt_held_to_pre_auth() -> None:
    async def go() -> None:
        conn, reader, _ = _conn(authenticated=True, age=lst.PRE_AUTH + 5)
        _later(reader, ws.client_frame(ws.OP_BINARY, b"z"), 0.2)
        assert await conn.recv(timeout=2) == b"z"

    asyncio.run(go())


def test_a_bad_frame_and_a_close_end_the_connection_as_closed() -> None:
    async def go() -> None:
        conn, reader, _ = _conn()
        reader.feed_data(ws.client_frame(ws.OP_TEXT, b"text"))
        with pytest.raises(lst.Closed, match="only binary and control frames"):
            await conn.recv(timeout=1)
        conn, reader, writer = _conn()
        reader.feed_data(ws.client_frame(ws.OP_CLOSE, b"") + ws.client_frame(ws.OP_BINARY, b"after"))
        with pytest.raises(lst.Closed, match="peer closed"):
            await conn.recv(timeout=1)
        assert writer.written == ws.encode(ws.OP_CLOSE, b"")
        conn, reader, _ = _conn()
        reader.feed_data(ws.client_frame(ws.OP_PONG, b"") + ws.client_frame(ws.OP_BINARY, b"next"))
        assert await conn.recv(timeout=1) == b"next"

    asyncio.run(go())


def test_loopback_allowed_doesnt_allow_public_addresses() -> None:
    assert lst.bindable("8.8.8.8", allow_loopback=True) is False
    assert lst.bindable("192.168.1.2", allow_loopback=True) is True
    assert lst.bindable("100.64.0.1") is True and lst.bindable("100.128.0.1") is False


def test_the_listener_thread_is_a_daemon_and_start_waits_ten_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    li = lst.Listener(echo, lambda: [LOOP], allow_loopback=True)
    waits: list[Any] = []
    real = li._ready.wait
    monkeypatch.setattr(li._ready, "wait", lambda timeout=None: waits.append(timeout) or real(timeout))
    li.start()
    try:
        assert li._thread is not None and li._thread.daemon is True
        assert waits == [10]
    finally:
        li.stop()


class _Loop:
    def __init__(self) -> None:
        self.calls: list[Any] = []

    def call_soon_threadsafe(self, fn: Any) -> None:
        self.calls.append(fn)


class _Thread:
    def __init__(self) -> None:
        self.joined: list[Any] = []

    def join(self, timeout: Any = None) -> None:
        self.joined.append(timeout)


def test_stop_waits_ten_seconds_for_the_thread() -> None:
    li = _idle()
    loop, thread = _Loop(), _Thread()
    li.loop, li._thread = loop, thread  # type: ignore[assignment]
    li.stop()  # not started its loop yet: nothing to set
    assert loop.calls == [] and thread.joined == [10]
    assert li.loop is None and li._thread is None


def test_stop_and_disconnect_without_a_running_loop_do_nothing() -> None:
    li = _idle()
    li.disconnect_all()
    li.stop()
    li.loop = _Loop()  # type: ignore[assignment]
    li.stop()  # a loop but no thread: nothing to stop
    assert li.loop is not None


def test_run_in_gives_back_the_result_and_waits_ten_seconds(running: lst.Listener, monkeypatch: pytest.MonkeyPatch) -> None:
    async def answer() -> int:
        return 42

    assert lst.run_in(running, answer()) == 42
    waited: list[Any] = []
    real = lst.asyncio.run_coroutine_threadsafe

    def spy(coro: Any, loop: Any) -> Any:
        future = real(coro, loop)
        original = future.result
        future.result = lambda timeout=None: waited.append(timeout) or original(timeout)  # type: ignore[method-assign]
        return future

    monkeypatch.setattr(lst.asyncio, "run_coroutine_threadsafe", spy)
    assert lst.run_in(running, answer()) == 42
    assert waited == [10]


def test_stopping_cancels_handlers_still_waiting_and_waits_for_them(addresses: list[Address],
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    ended: list[str] = []
    errors: list[Any] = []
    monkeypatch.setattr(threading, "excepthook", lambda args: errors.append(args.exc_value))

    async def waits(conn: lst.Conn) -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await asyncio.sleep(0)
            ended.append("cancelled")
            raise

    li = lst.Listener(waits, lambda: addresses, allow_loopback=True)
    li.start()
    s = handshake(li.port)
    assert wait_for(lambda: li.unauthenticated_count == 1)
    li.stop()
    s.close()
    assert ended == ["cancelled"] and errors == []
    quiet = lst.Listener(waits, lambda: addresses, allow_loopback=True)
    quiet.start()
    quiet.stop()  # nothing to cancel
    assert errors == []


def test_stopping_gives_tasks_and_servers_two_seconds(addresses: list[Address], monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, Any]] = []

    class Spy:
        def __getattr__(self, name: str) -> Any:
            return getattr(asyncio, name)

        @staticmethod
        async def wait(tasks: Any, timeout: Any = None) -> Any:
            seen.append(("wait", timeout))
            return await asyncio.wait(tasks, timeout=timeout)

        @staticmethod
        async def wait_for(aw: Any, timeout: Any) -> Any:
            name = getattr(aw, "__qualname__", "")
            if "wait_closed" in name:
                seen.append(("wait_closed", timeout))
            return await asyncio.wait_for(aw, timeout)

    async def waits(conn: lst.Conn) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(lst, "asyncio", Spy())
    li = lst.Listener(waits, lambda: addresses, allow_loopback=True)
    li.start()
    s = handshake(li.port)
    assert wait_for(lambda: li.unauthenticated_count == 1)
    li.stop()
    s.close()
    assert ("wait", 2) in seen and ("wait_closed", 2) in seen
    assert all(t == 2 for _, t in seen)


def test_a_full_rate_answer_is_false_and_a_minute_old_one_still_counts() -> None:
    now = [0.0]
    li = lst.Listener(echo, lambda: [], clock=lambda: now[0])
    for _ in range(lst.PER_IP):
        assert li._allow("10.0.0.9") is True
    assert li._allow("10.0.0.9") is False
    now[0] = 60.0
    assert li._allow("10.0.0.9") is False
    now[0] = 60.5
    assert li._allow("10.0.0.9") is True


def _accept(li: lst.Listener, peer: Any) -> _Writer:
    async def go() -> _Writer:
        reader = asyncio.StreamReader()
        reader.feed_eof()
        writer = _Writer(peer)
        await li._accept(reader, writer)  # type: ignore[arg-type]
        return writer
    return asyncio.run(go())


def test_connections_are_counted_per_address_not_per_port() -> None:
    li = lst.Listener(echo, lambda: [], clock=lambda: 100.0)
    for port in range(lst.PER_IP):
        assert _accept(li, ("10.0.0.1", 40000 + port)).written == ws.REFUSED  # let in: no upgrade came
    assert set(li._attempts) == {"10.0.0.1"}
    assert _accept(li, ("10.0.0.1", 50000)).written == b""
    assert _accept(li, ("10.0.0.2", 50000)).written == ws.REFUSED
    _accept(li, None)
    assert "?" in li._attempts


def test_the_rate_table_keeps_every_address_ever_seen() -> None:
    """Today's behaviour, not the intended one (see batch 642, "Bugs found"): past 1,024 addresses the
    table is meant to forget quiet ones, but `_allow` never leaves an entry empty, so none goes."""
    now = [0.0]
    li = lst.Listener(echo, lambda: [], clock=lambda: now[0])
    for i in range(1030):
        li._allow(f"10.0.{i // 256}.{i % 256}")
    now[0] = 3600.0
    assert li._allow("10.9.9.9") is True
    assert len(li._attempts) == 1031 and all(li._attempts.values())
