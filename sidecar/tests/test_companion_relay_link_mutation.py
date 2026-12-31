"""Mutation tests for the PC's link to a companion relay (companion/relay_link.py, MC-008): the server
frames it reads, a phone's connection through it, how it signs in, keeps the phone list current and
passes frames on, and how it retries and stops. A scripted relay on 127.0.0.1 stands in for the real
one, so each test can say exactly what the relay sends."""

from __future__ import annotations

import asyncio
import contextlib
import gc
import hashlib
import json
import socket
import threading
import time
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from fabric_desktop.companion import relay as R
from fabric_desktop.companion import relay_link as L
from fabric_desktop.companion import ws
from fabric_desktop.companion.listener import Closed

KEY = bytes(range(32))
OK = b"HTTP/1.1 101 Switching Protocols\r\n\r\n"


# ---- decode_server


def test_a_frame_needs_two_bytes_and_an_empty_one_is_two() -> None:
    assert L.decode_server(b"") is None and L.decode_server(b"\x82") is None
    assert L.decode_server(b"\x82\x00") == (ws.Frame(ws.OP_BINARY, b""), 2)


@pytest.mark.parametrize("head", [b"\xc2\x00", b"\xa2\x00", b"\x92\x00", b"\x02\x00", b"\x01\x00", b"\x82\x80"])
def test_reserved_bits_a_missing_fin_or_a_mask_are_refused(head: bytes) -> None:
    with pytest.raises(ws.WsError, match="not a server frame"):
        L.decode_server(head + bytes(8))


def test_any_opcode_with_fin_and_no_mask_is_read() -> None:
    assert L.decode_server(b"\x81\x02hi") == (ws.Frame(ws.OP_TEXT, b"hi"), 4)
    assert L.decode_server(b"\x89\x00") == (ws.Frame(ws.OP_PING, b""), 2)


@pytest.mark.parametrize("size", [126, 300, 65535, 65536, 70000])
def test_long_frames_are_read_whole_and_not_before(size: int) -> None:
    data = ws.encode(ws.OP_BINARY, b"x" * size)
    at = len(data) - size
    assert L.decode_server(data + b"next") == (ws.Frame(ws.OP_BINARY, b"x" * size), len(data))
    assert L.decode_server(data[:-1]) is None
    assert L.decode_server(data[:at - 1]) is None


def test_an_extended_length_of_nothing_is_complete_at_its_header() -> None:
    assert L.decode_server(b"\x82\x7e\x00\x00") == (ws.Frame(ws.OP_BINARY, b""), 4)
    assert L.decode_server(b"\x82\x7e\x00") is None
    assert L.decode_server(b"\x82\x7f" + bytes(8)) == (ws.Frame(ws.OP_BINARY, b""), 10)
    assert L.decode_server(b"\x82\x7f" + bytes(7)) is None


def test_a_frame_may_be_as_large_as_a_websocket_message_and_no_larger() -> None:
    at_limit = b"\x82\x7f" + ws.MAX_PAYLOAD.to_bytes(8, "big")
    assert L.decode_server(at_limit + b"partial") is None
    with pytest.raises(ws.WsError, match="too large"):
        L.decode_server(b"\x82\x7f" + (ws.MAX_PAYLOAD + 1).to_bytes(8, "big"))
    with pytest.raises(ws.WsError, match="too large"):
        L.decode_server(b"\x82\x7f\x01" + bytes(7))  # the length's top byte counts too


# ---- a phone's connection


def _link(**kw: Any) -> L.RelayLink:
    return L.RelayLink(kw.pop("handler", None), KEY, "127.0.0.1", kw.pop("port", 9), kw.pop("phones", lambda: []), **kw)


def test_the_limits_have_their_documented_values() -> None:
    assert L.RECHECK == 5.0 and L.BACKOFF == (1.0, 2.0, 5.0, 15.0, 30.0)


def test_a_new_phone_connection_isnt_signed_in_and_holds_64_messages() -> None:
    async def go() -> None:
        conn = L.RelayConn(_link(), 7)
        assert conn.is_authenticated is False and conn.peer == "relay:7"
        assert conn.inbox.maxsize == 64

    asyncio.run(go())


def test_sixteen_phones_may_sign_in_through_the_relay() -> None:
    async def go() -> None:
        link = _link()
        conns = [L.RelayConn(link, i) for i in range(17)]
        link.conns = dict(enumerate(conns))
        conns[16].authenticated()  # not counted yet: no one is signed in
        conns[16].is_authenticated = False
        for c in conns[:15]:
            c.authenticated()
        conns[15].authenticated()
        assert conns[15].is_authenticated is True
        conns[15].authenticated()  # again: nothing changes
        with pytest.raises(Closed, match="too many phones"):
            conns[16].authenticated()
        assert conns[16].is_authenticated is False

    asyncio.run(go())


def test_before_signing_in_a_wait_ends_with_pre_auth() -> None:
    async def go() -> None:
        late = L.RelayConn(_link(), 1)
        late.opened -= L.PRE_AUTH + 5
        asyncio.get_running_loop().call_later(0.2, late.inbox.put_nowait, b"x")
        with pytest.raises(Closed, match="timed out"):
            await late.recv(timeout=2)
        fresh = L.RelayConn(_link(), 2)
        asyncio.get_running_loop().call_later(0.2, fresh.inbox.put_nowait, b"y")
        assert await fresh.recv(timeout=2) == b"y"
        signed = L.RelayConn(_link(), 3)
        signed.authenticated()
        signed.opened -= L.PRE_AUTH + 5
        asyncio.get_running_loop().call_later(0.2, signed.inbox.put_nowait, b"z")
        assert await signed.recv(timeout=2) == b"z"

    asyncio.run(go())


@pytest.mark.parametrize("signed_in", [False, True])
def test_a_wait_with_no_time_given_is_the_deadline_before_signing_in_and_idle_after(
        signed_in: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(L, "DEADLINE", 0.2 if signed_in else 5.0)
    monkeypatch.setattr(L, "IDLE_SECONDS", 5.0 if signed_in else 0.2)

    async def go() -> None:
        conn = L.RelayConn(_link(), 1)
        if signed_in:
            conn.authenticated()
        asyncio.get_running_loop().call_later(0.5, conn.inbox.put_nowait, b"a")
        assert await conn.recv() == b"a"

    asyncio.run(go())


def test_a_phone_that_left_ends_the_wait() -> None:
    async def go() -> None:
        conn = L.RelayConn(_link(), 1)
        conn.inbox.put_nowait(None)
        with pytest.raises(Closed, match="phone left"):
            await conn.recv(timeout=1)

    asyncio.run(go())


def test_sending_needs_the_relay() -> None:
    async def go() -> None:
        with pytest.raises(Closed, match="not connected"):
            await _link().send(b"x")
        with pytest.raises(Closed, match="not connected"):
            await L.RelayConn(_link(), 1).send(b"x")

    asyncio.run(go())


def test_a_phone_list_that_cant_be_read_lets_nobody_in() -> None:
    def broken() -> list[bytes]:
        raise OSError("store")

    assert _link(phones=broken)._phone_list() == []
    assert _link(phones=lambda: [b"b", b"a", b"a"])._phone_list() == sorted(
        {hashlib.sha256(b"a").hexdigest(), hashlib.sha256(b"b").hexdigest()})


# ---- a scripted relay


class FakeRelay:
    def __init__(self) -> None:
        self.accepted = asyncio.Event()
        self.buffer = b""
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None

    async def start(self) -> int:
        self.server = await asyncio.start_server(self._accept, "127.0.0.1", 0)
        return self.server.sockets[0].getsockname()[1]

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader, self.writer = reader, writer
        self.accepted.set()

    async def head(self) -> bytes:
        await asyncio.wait_for(self.accepted.wait(), 3)
        assert self.reader is not None
        return await asyncio.wait_for(self.reader.readuntil(b"\r\n\r\n"), 3)

    def raw(self, data: bytes) -> None:
        assert self.writer is not None
        self.writer.write(data)

    def say(self, payload: bytes, opcode: int = ws.OP_BINARY) -> None:
        self.raw(ws.encode(opcode, payload))

    async def heard(self, timeout: float = 3) -> bytes:
        async def one() -> bytes:
            assert self.reader is not None
            while True:
                got = ws.decode(self.buffer)
                if got is not None:
                    frame, used = got
                    self.buffer = self.buffer[used:]
                    return frame.payload
                chunk = await self.reader.read(65536)
                if not chunk:
                    raise ConnectionError("closed")
                self.buffer += chunk
        return await asyncio.wait_for(one(), timeout)

    async def quiet(self, seconds: float = 0.4) -> bool:
        """True when the link sends nothing for ``seconds``."""
        try:
            await self.heard(seconds)
        except TimeoutError:
            return True
        return False

    def close(self) -> None:
        if self.writer is not None:
            self.writer.close()
        self.server.close()


async def _signed_in(relay: FakeRelay, link: L.RelayLink) -> tuple[asyncio.Task[None], dict[str, Any]]:
    link._stopping = asyncio.Event()
    task = asyncio.get_running_loop().create_task(link._session())
    await relay.head()
    relay.raw(OK)
    challenge = bytes(range(32, 64))
    relay.say(json.dumps({"t": "challenge", "c": R.b64(challenge)}).encode())
    hello = json.loads(await relay.heard())
    hello["challenge"] = challenge
    relay.say(json.dumps({"t": "ready", "id": link.routing_id}).encode())
    for _ in range(100):
        if link.connected:
            break
        await asyncio.sleep(0.01)
    assert link.connected
    return task, hello


async def _finish(link: L.RelayLink, task: asyncio.Task[None], relay: FakeRelay) -> None:
    assert link._stopping is not None
    link._stopping.set()
    task.cancel()  # before the relay hangs up, so the link never reads at its end
    with contextlib.suppress(BaseException):
        await task
    relay.close()


def _run(body: Any, **kw: Any) -> None:
    async def go() -> None:
        relay = FakeRelay()
        port = await relay.start()
        link = _link(port=port, **kw)
        try:
            await body(relay, link)
        finally:
            relay.close()
    asyncio.run(go())


def test_the_link_signs_the_challenge_and_names_its_phones() -> None:
    async def body(relay: FakeRelay, link: L.RelayLink) -> None:
        task, hello = await _signed_in(relay, link)
        assert hello["role"] == "pc" and hello["key"] == R.b64(link.public)
        assert hello["phones"] == [hashlib.sha256(b"phone").hexdigest()]
        Ed25519PrivateKey.from_private_bytes(KEY).public_key().verify(
            R.unb64(hello["sig"]), b"kfrelay:pc|" + hello["challenge"])
        await _finish(link, task, relay)

    _run(body, phones=lambda: [b"phone"])


@pytest.mark.parametrize(("answer", "why"), [(b"HTTP/1.1 400 Bad Request\r\n\r\n", "refused the upgrade"),
                                             (b"HTTP/1.1 1010 x\r\n\r\n", "refused the upgrade")])
def test_a_refused_upgrade_ends_the_session(answer: bytes, why: str) -> None:
    async def body(relay: FakeRelay, link: L.RelayLink) -> None:
        link._stopping = asyncio.Event()
        task = asyncio.get_running_loop().create_task(link._session())
        await relay.head()
        relay.raw(answer + ws.encode(ws.OP_BINARY, json.dumps({"t": "challenge", "c": R.b64(bytes(32))}).encode()))
        with pytest.raises(Closed, match=why):
            await asyncio.wait_for(task, 3)
        assert link._writer is None

    _run(body)


def test_a_close_from_the_relay_ends_the_session_even_with_more_behind_it() -> None:
    async def body(relay: FakeRelay, link: L.RelayLink) -> None:
        link._stopping = asyncio.Event()
        task = asyncio.get_running_loop().create_task(link._session())
        await relay.head()
        relay.raw(OK)
        relay.say(b"", ws.OP_CLOSE)
        relay.say(json.dumps({"t": "challenge", "c": R.b64(bytes(32))}).encode())
        with pytest.raises(Closed, match="relay closed"):
            await asyncio.wait_for(task, 3)

    _run(body)


def test_a_relay_that_hangs_up_ends_the_session() -> None:
    """The link runs on a thread of its own here: a link that kept reading after the relay hung up
    would never give its loop back, so only a join with a time limit can tell."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    link = _link(port=server.getsockname()[1])
    outcome: list[BaseException | None] = []

    def run() -> None:
        async def go() -> None:
            link._stopping = asyncio.Event()
            await link._session()
        try:
            asyncio.run(go())
            outcome.append(None)
        except BaseException as exc:  # noqa: BLE001 - kept for the assert below
            outcome.append(exc)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    conn, _ = server.accept()
    conn.settimeout(3)
    head = b""
    while not head.endswith(b"\r\n\r\n"):
        head += conn.recv(1)
    conn.sendall(OK)
    conn.close()
    server.close()
    thread.join(2)
    assert not thread.is_alive(), "the link kept reading after the relay hung up"
    assert len(outcome) == 1 and isinstance(outcome[0], Closed) and str(outcome[0]) == "relay closed"


def test_a_relay_that_wont_have_this_pc_ends_the_session() -> None:
    async def body(relay: FakeRelay, link: L.RelayLink) -> None:
        link._stopping = asyncio.Event()
        task = asyncio.get_running_loop().create_task(link._session())
        await relay.head()
        relay.raw(OK)
        relay.say(b"", ws.OP_PING)  # passed over
        relay.say(json.dumps({"t": "challenge", "c": R.b64(bytes(32))}).encode())
        await relay.heard()
        relay.say(json.dumps({"t": "error", "code": "busy"}).encode())
        with pytest.raises(Closed, match="refused this PC"):
            await asyncio.wait_for(task, 3)
        assert link.connected is False

    _run(body)


def test_the_session_ends_when_the_link_is_turned_off() -> None:
    on = {"v": True}

    async def body(relay: FakeRelay, link: L.RelayLink) -> None:
        task, _ = await _signed_in(relay, link)
        on["v"] = False
        relay.say(R.pc_frame(R.DATA, 99, b"wake"))
        await asyncio.wait_for(task, 3)
        assert link._writer is None

    _run(body, enabled=lambda: on["v"])


def test_a_changed_phone_list_is_sent_on_channel_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(L, "RECHECK", 0.2)
    phones = [b"one"]

    async def body(relay: FakeRelay, link: L.RelayLink) -> None:
        task, _ = await _signed_in(relay, link)
        assert await relay.quiet(0.5)  # unchanged: nothing sent
        phones.append(b"two")
        frame = await relay.heard()
        assert frame[:9] == R.pc_frame(R.PHONES, 0)
        assert json.loads(frame[9:]) == {"phones": sorted(hashlib.sha256(p).hexdigest() for p in phones)}
        await _finish(link, task, relay)

    _run(body, phones=lambda: list(phones))


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now


def test_the_phone_list_is_checked_every_recheck_even_while_busy(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = _Clock()
    monkeypatch.setattr(L, "time", clock)
    asked: list[int] = []

    def phones() -> list[bytes]:
        asked.append(1)
        return [b"one"] if len(asked) < 3 else [b"one", b"two"]

    async def body(relay: FakeRelay, link: L.RelayLink) -> None:
        task, _ = await _signed_in(relay, link)
        assert len(asked) == 1
        for _ in range(3):
            relay.say(R.pc_frame(R.DATA, 99, b"busy"))
        assert await relay.quiet(0.3)
        assert len(asked) == 1  # frames keep coming and RECHECK hasn't passed: not asked again
        clock.now += L.RECHECK  # exactly RECHECK later
        relay.say(R.pc_frame(R.DATA, 99, b"busy"))
        assert await relay.quiet(0.3)
        assert len(asked) == 2
        clock.now += L.RECHECK
        relay.say(R.pc_frame(R.DATA, 99, b"busy"))
        assert (await relay.heard())[:9] == R.pc_frame(R.PHONES, 0)
        await _finish(link, task, relay)

    _run(body, phones=phones)


def test_a_frame_from_the_relay_needs_its_nine_byte_header() -> None:
    async def body(relay: FakeRelay, link: L.RelayLink) -> None:
        task, _ = await _signed_in(relay, link)
        relay.say(R.pc_frame(R.DATA, 5))  # nine bytes, for no one: passed over
        relay.say(R.pc_frame(R.DATA, 5)[:8])
        with pytest.raises(Closed, match="bad frame"):
            await asyncio.wait_for(task, 3)

    _run(body)


async def _echo(conn: L.RelayConn, channel: str) -> None:
    assert channel == "companion-relay"
    while True:
        msg = await conn.recv(timeout=5)
        if msg == b"bye":
            return
        await conn.send(b"echo:" + msg)


def test_a_phone_is_served_and_its_end_is_told_to_the_relay() -> None:
    async def body(relay: FakeRelay, link: L.RelayLink) -> None:
        task, _ = await _signed_in(relay, link)
        relay.say(R.pc_frame(R.OPEN, 4, bytes(32)))
        relay.say(R.pc_frame(R.DATA, 4, b"hi"))
        assert await relay.heard() == R.pc_frame(R.DATA, 4, b"echo:hi")
        relay.say(R.pc_frame(R.OPEN, 4, bytes(32)))  # already open: refused
        assert await relay.heard() == R.pc_frame(R.CLOSE, 4)
        relay.say(R.pc_frame(R.DATA, 4, b"bye"))
        assert await relay.heard() == R.pc_frame(R.CLOSE, 4)
        assert link.conns == {}
        await _finish(link, task, relay)

    _run(body, handler=_echo)


def test_a_phone_the_relay_closed_isnt_closed_again() -> None:
    ended: list[str] = []

    async def handler(conn: L.RelayConn, channel: str) -> None:
        try:
            await conn.recv(timeout=5)
        except Closed as exc:
            ended.append(str(exc))

    async def body(relay: FakeRelay, link: L.RelayLink) -> None:
        task, _ = await _signed_in(relay, link)
        relay.say(R.pc_frame(R.OPEN, 6, bytes(32)))
        relay.say(R.pc_frame(R.CLOSE, 77))  # no such phone: passed over
        relay.say(R.pc_frame(R.CLOSE, 6))
        assert await relay.quiet()
        assert ended == ["phone left"] and link.conns == {}
        await _finish(link, task, relay)

    _run(body, handler=handler)


@pytest.mark.parametrize(("others", "refused"), [(31, False), (32, True)])
def test_at_most_thirty_two_phones_are_open_at_once(others: int, refused: bool) -> None:
    async def body(relay: FakeRelay, link: L.RelayLink) -> None:
        task, _ = await _signed_in(relay, link)
        for i in range(others):
            link.conns[1000 + i] = L.RelayConn(link, 1000 + i)
        relay.say(R.pc_frame(R.OPEN, 8, bytes(32)))
        if refused:
            assert await relay.heard() == R.pc_frame(R.CLOSE, 8)
        else:
            relay.say(R.pc_frame(R.DATA, 8, b"hi"))
            assert await relay.heard() == R.pc_frame(R.DATA, 8, b"echo:hi")
        await _finish(link, task, relay)

    _run(body, handler=_echo)


def test_a_phone_flooding_the_pc_is_dropped() -> None:
    started = asyncio.Event

    async def body(relay: FakeRelay, link: L.RelayLink) -> None:
        gate = started()

        async def slow(conn: L.RelayConn, channel: str) -> None:
            await gate.wait()

        link.handler = slow
        task, _ = await _signed_in(relay, link)
        relay.say(R.pc_frame(R.OPEN, 9, bytes(32)))
        for i in range(64):
            relay.say(R.pc_frame(R.DATA, 9, bytes([i])))
        assert await relay.quiet()
        assert 9 in link.conns and link.conns[9].inbox.full()
        relay.say(R.pc_frame(R.DATA, 9, b"one too many"))
        assert await relay.heard() == R.pc_frame(R.CLOSE, 9)
        assert 9 not in link.conns
        gate.set()
        await _finish(link, task, relay)

    _run(body)


# ---- starting, retrying and stopping


def test_the_thread_is_a_daemon_and_start_and_stop_wait_ten_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    link = _link(enabled=lambda: False)
    waits: list[Any] = []
    real_wait = link._ready.wait
    monkeypatch.setattr(link._ready, "wait", lambda timeout=None: waits.append(timeout) or real_wait(timeout))
    link.start()
    thread = link._thread
    assert thread is not None
    daemon = thread.daemon
    joins: list[Any] = []
    real_join = thread.join
    monkeypatch.setattr(thread, "join", lambda timeout=None: joins.append(timeout) or real_join(timeout))
    link.stop()
    assert daemon is True and waits == [10]
    assert joins == [10] and not thread.is_alive()
    assert link._thread is None and link.loop is None


class _Loop:
    def __init__(self) -> None:
        self.calls: list[Any] = []

    def call_soon_threadsafe(self, fn: Any) -> None:
        self.calls.append(fn)


def test_stop_before_the_loop_is_ready_does_nothing() -> None:
    link = _link()
    link.stop()  # never started
    loop = _Loop()
    link.loop = loop  # type: ignore[assignment]
    link.stop()  # a loop but no stopping event yet: nothing to set
    assert loop.calls == [] and link.loop is None
    link._stopping = asyncio.Event()
    link.stop()  # a stopping event but no loop: nothing to call
    link.loop = loop  # type: ignore[assignment]
    link.stop()
    assert loop.calls == [link._stopping.set]


def _backoff(monkeypatch: pytest.MonkeyPatch, link: L.RelayLink, outcomes: list[bool]) -> tuple[list[float], list[bool]]:
    """Runs ``_main`` with a session that fails or ends well as ``outcomes`` says; no real waits."""
    waits: list[float] = []
    connected_after: list[bool] = []
    left = list(outcomes)

    async def session() -> None:
        assert link._stopping is not None
        link.connected = True
        if not left:
            link._stopping.set()
            return
        if not left.pop(0):
            raise OSError("no relay")

    class Spy:
        def __getattr__(self, name: str) -> Any:
            return getattr(asyncio, name)

        @staticmethod
        async def wait_for(aw: Any, timeout: float) -> Any:
            waits.append(timeout)
            aw.close()
            connected_after.append(link.connected)
            raise TimeoutError

    monkeypatch.setattr(L, "asyncio", Spy())
    link._session = session  # type: ignore[method-assign]
    asyncio.run(link._main())
    return waits, connected_after


def test_retries_back_off_and_a_good_session_starts_again(monkeypatch: pytest.MonkeyPatch) -> None:
    link = _link()
    waits, connected = _backoff(monkeypatch, link, [False] * 6 + [True, False])
    assert waits == [1.0, 2.0, 5.0, 15.0, 30.0, 30.0, 1.0, 2.0, 1.0]
    assert connected == [False] * 9


def test_a_turned_off_link_waits_without_connecting(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def enabled() -> bool:
        calls["n"] += 1
        if calls["n"] > 3:
            assert link._stopping is not None
            link._stopping.set()
        return False

    link = _link(enabled=enabled)
    waits, _ = _backoff(monkeypatch, link, [])
    assert waits == [1.0, 2.0, 5.0, 15.0]


def test_stopping_cancels_phones_still_being_served_and_waits_two_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    cancelled: list[bool] = []
    waited: list[Any] = []
    held: list[asyncio.Task[None]] = []

    async def session() -> None:
        async def phone() -> None:
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                await asyncio.sleep(0)
                cancelled.append(True)
                raise
        # held like the link holds the phones it serves: the loop keeps only weak references to tasks, so an
        # unheld one can be collected before stopping cancels it (gc.collect makes that happen every run)
        held.append(asyncio.get_running_loop().create_task(phone()))
        await asyncio.sleep(0)
        gc.collect()
        assert link._stopping is not None
        link._stopping.set()

    class Spy:
        def __getattr__(self, name: str) -> Any:
            return getattr(asyncio, name)

        @staticmethod
        async def wait(tasks: Any, timeout: Any = None) -> Any:
            waited.append(timeout)
            return await asyncio.wait(tasks, timeout=timeout)

    link = _link()
    monkeypatch.setattr(L, "asyncio", Spy())
    link._session = session  # type: ignore[method-assign]

    async def main_then_check() -> None:
        await link._main()
        assert cancelled == [True]  # cancelled by stopping, not by asyncio.run's clean-up

    asyncio.run(main_then_check())
    assert waited == [2]
    quiet = _link(enabled=lambda: False)
    t0 = time.monotonic()
    monkeypatch.setattr(L, "BACKOFF", (0.01,))

    async def stop_soon() -> None:
        asyncio.get_running_loop().call_later(0.05, lambda: quiet._stopping and quiet._stopping.set())
        await quiet._main()

    asyncio.run(stop_soon())  # nothing left to cancel: fine
    # wall clock: the loop really waits (0.01 s backoff, stop after 0.05 s), so CPU time would miss a hang
    assert time.monotonic() - t0 < 2
