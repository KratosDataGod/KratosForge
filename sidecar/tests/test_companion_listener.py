"""The companion listener (MC-003): explicit binds, bounded pre-auth, caps, and rebind on change.

Real sockets on 127.0.0.1 (loopback is allowed only with allow_loopback, which only tests set)."""

from __future__ import annotations

import base64
import socket
import threading
import time
from collections.abc import Iterator

import pytest

from fabric_desktop.companion import listener as lst
from fabric_desktop.companion import ws
from fabric_desktop.companion.netprofile import Address

LOOP = Address("127.0.0.1", "lo", "Private")
KEY = base64.b64encode(b"0123456789abcdef").decode()


def upgrade(*extra: str) -> bytes:
    lines = [f"GET {ws.PATH} HTTP/1.1", "Host: x", "Connection: Upgrade", "Upgrade: websocket",
             "Sec-WebSocket-Version: 13", f"Sec-WebSocket-Key: {KEY}", *extra]
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


def read_until_closed(s: socket.socket, timeout: float = 3.0) -> bytes:
    s.settimeout(timeout)
    out = b""
    try:
        while chunk := s.recv(65536):
            out += chunk
    except (TimeoutError, ConnectionError):
        pass
    return out


def read_frame(s: socket.socket) -> ws.Frame:
    """A server frame (unmasked): read it by hand."""
    s.settimeout(3)
    head = s.recv(2)
    n = head[1] & 0x7F
    if n == 126:
        n = int.from_bytes(s.recv(2), "big")
    elif n == 127:
        n = int.from_bytes(s.recv(8), "big")
    body = b""
    while len(body) < n:
        body += s.recv(n - len(body))
    return ws.Frame(head[0] & 0x0F, body)


def handshake(port: int) -> socket.socket:
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    s.sendall(upgrade())
    got = b""
    while not got.endswith(b"\r\n\r\n"):
        chunk = s.recv(1)
        if not chunk:
            break
        got += chunk
    assert b"101 Switching Protocols" in got, got
    return s


async def echo(conn: lst.Conn) -> None:
    """Authenticates on b'auth', echoes everything else."""
    while True:
        msg = await conn.recv()
        if msg == b"auth":
            conn.authenticated()
            await conn.send(b"ok")
        else:
            await conn.send(msg)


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


def wait_for(cond, timeout: float = 3.0) -> bool:  # type: ignore[no-untyped-def]
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def test_binds_the_given_address_only(running: lst.Listener) -> None:
    assert running.bound == ["127.0.0.1"] and running.port > 0


def test_upgrade_then_echo(running: lst.Listener) -> None:
    s = handshake(running.port)
    s.sendall(ws.client_frame(ws.OP_BINARY, b"hello"))
    assert read_frame(s) == ws.Frame(ws.OP_BINARY, b"hello")
    s.sendall(ws.client_frame(ws.OP_PING, b"p"))
    assert read_frame(s) == ws.Frame(ws.OP_PONG, b"p")
    s.sendall(ws.client_frame(ws.OP_CLOSE, b""))
    assert read_frame(s).opcode == ws.OP_CLOSE
    s.close()


def test_a_browser_page_is_refused(running: lst.Listener) -> None:
    s = socket.create_connection(("127.0.0.1", running.port), timeout=3)
    s.sendall(upgrade("Origin: https://evil.example"))
    assert read_until_closed(s).startswith(b"HTTP/1.1 400")


def test_an_oversized_header_is_refused(running: lst.Listener) -> None:
    s = socket.create_connection(("127.0.0.1", running.port), timeout=3)
    try:
        s.sendall(upgrade("X-Pad: " + "a" * (ws.MAX_HEADER + 256)))
    except OSError:
        pass  # the listener may close while we are still sending
    assert read_until_closed(s) in (b"", ws.REFUSED)
    assert wait_for(lambda: running.unauthenticated_count == 0)


def test_a_bad_frame_closes_the_connection(running: lst.Listener) -> None:
    s = handshake(running.port)
    s.sendall(ws.client_frame(ws.OP_TEXT, b"hi"))
    assert read_until_closed(s) == b""
    assert wait_for(lambda: running.unauthenticated_count == 0)


def test_a_slow_upgrade_is_cut(monkeypatch: pytest.MonkeyPatch, running: lst.Listener) -> None:
    monkeypatch.setattr(lst, "DEADLINE", 0.3)
    s = socket.create_connection(("127.0.0.1", running.port), timeout=3)
    s.sendall(upgrade()[:20])
    started = time.monotonic()
    assert read_until_closed(s).startswith(b"HTTP/1.1 400")
    # wall clock: waits on a socket and the server's deadline
    assert time.monotonic() - started < 2


def test_silence_before_the_first_message_is_cut(monkeypatch: pytest.MonkeyPatch, running: lst.Listener) -> None:
    monkeypatch.setattr(lst, "DEADLINE", 0.3)
    s = handshake(running.port)
    started = time.monotonic()
    assert read_until_closed(s) == b""
    # wall clock: waits on a socket and the server's deadline
    assert time.monotonic() - started < 2


def test_the_handshake_must_finish_within_pre_auth(monkeypatch: pytest.MonkeyPatch, running: lst.Listener) -> None:
    monkeypatch.setattr(lst, "DEADLINE", 0.4)
    monkeypatch.setattr(lst, "PRE_AUTH", 0.6)
    s = handshake(running.port)
    started = time.monotonic()
    for _ in range(10):  # keep talking, but never authenticate
        try:
            s.sendall(ws.client_frame(ws.OP_BINARY, b"x"))
            read_frame(s)
        except (OSError, IndexError):
            break
        time.sleep(0.1)
    # wall clock: waits on a socket and the server's deadline
    assert time.monotonic() - started < 1.5
    assert read_until_closed(s) == b""


def test_per_ip_limit(monkeypatch: pytest.MonkeyPatch, addresses: list[Address]) -> None:
    li = lst.Listener(echo, lambda: addresses, allow_loopback=True)
    li.start()
    try:
        socks = [socket.create_connection(("127.0.0.1", li.port), timeout=3) for _ in range(lst.PER_IP)]
        extra = socket.create_connection(("127.0.0.1", li.port), timeout=3)
        extra.sendall(upgrade())
        assert read_until_closed(extra) == b""  # closed without a word
        for s in socks:
            s.close()
    finally:
        li.stop()


def test_per_ip_window_slides() -> None:
    now = [0.0]
    li = lst.Listener(echo, lambda: [], clock=lambda: now[0])
    assert all(li._allow("10.0.0.9") for _ in range(lst.PER_IP))
    assert not li._allow("10.0.0.9")
    assert li._allow("10.0.0.10")
    now[0] = 61
    assert li._allow("10.0.0.9")


def test_unauthenticated_cap(monkeypatch: pytest.MonkeyPatch, running: lst.Listener) -> None:
    monkeypatch.setattr(lst, "MAX_UNAUTHENTICATED", 2)
    held = [socket.create_connection(("127.0.0.1", running.port), timeout=3) for _ in range(2)]
    assert wait_for(lambda: running.unauthenticated_count == 2)
    extra = socket.create_connection(("127.0.0.1", running.port), timeout=3)
    extra.sendall(upgrade())
    assert read_until_closed(extra) == b""
    for s in held:
        s.close()


def test_authenticated_cap(monkeypatch: pytest.MonkeyPatch, running: lst.Listener) -> None:
    monkeypatch.setattr(lst, "MAX_AUTHENTICATED", 1)
    first = handshake(running.port)
    first.sendall(ws.client_frame(ws.OP_BINARY, b"auth"))
    assert read_frame(first).payload == b"ok"
    assert running.authenticated_count == 1 and running.unauthenticated_count == 0
    second = handshake(running.port)
    second.sendall(ws.client_frame(ws.OP_BINARY, b"auth"))
    assert read_until_closed(second) == b""
    assert running.authenticated_count == 1
    first.close()
    assert wait_for(lambda: running.authenticated_count == 0)


def test_disconnect_all_keeps_listening(running: lst.Listener) -> None:
    s = handshake(running.port)
    s.sendall(ws.client_frame(ws.OP_BINARY, b"auth"))
    assert read_frame(s).payload == b"ok"
    running.disconnect_all()
    assert read_until_closed(s) == b""
    again = handshake(running.port)
    again.close()


def test_an_address_change_closes_everything_and_unbinds(addresses: list[Address], running: lst.Listener) -> None:
    s = handshake(running.port)
    s.sendall(ws.client_frame(ws.OP_BINARY, b"auth"))
    assert read_frame(s).payload == b"ok"
    port = running.port
    addresses.clear()  # a profile switched to Public
    assert wait_for(lambda: running.bound == [])
    assert read_until_closed(s) == b""
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=1)
    addresses.append(LOOP)  # back on a Private network: bound again, same port
    assert wait_for(lambda: running.bound == ["127.0.0.1"])
    assert running.port == port
    handshake(port).close()


def test_failing_to_ask_binds_nothing() -> None:
    def boom() -> list[Address]:
        raise OSError("no answer")

    li = lst.Listener(echo, boom, allow_loopback=True)
    li.start()
    try:
        assert li.bound == []
    finally:
        li.stop()


def test_unbindable_addresses_are_skipped() -> None:
    li = lst.Listener(echo, lambda: [Address("0.0.0.0", "x", "Private"), Address("8.8.8.8", "x", "Private"), LOOP])  # noqa: S104 - checking it is refused
    li.start()
    try:
        assert li.bound == []  # loopback too, outside tests
    finally:
        li.stop()


@pytest.mark.parametrize("ip,ok", [
    ("0.0.0.0", False), ("::", False), ("127.0.0.1", False), ("::1", False), ("8.8.8.8", False),  # noqa: S104 - checking it is refused
    ("2001:4860::1", False), ("224.0.0.1", False), ("fe80::1", False), ("nonsense", False),
    ("192.168.1.20", True), ("10.0.0.5", True), ("172.16.4.4", True), ("fd12:3456::20", True),
    ("100.101.102.103", True),
])
def test_bindable(ip: str, ok: bool) -> None:
    assert lst.bindable(ip) is ok


def test_bindable_allows_loopback_only_when_asked() -> None:
    assert lst.bindable("127.0.0.1", allow_loopback=True)
    assert not lst.bindable("0.0.0.0", allow_loopback=True)  # noqa: S104 - checking it is refused


def test_stop_closes_connections(addresses: list[Address]) -> None:
    li = lst.Listener(echo, lambda: addresses, allow_loopback=True)
    li.start()
    s = handshake(li.port)
    li.stop()
    assert read_until_closed(s) == b""
    assert not any(t.name == "companion-listener" for t in threading.enumerate())
