"""Mutation tests for the blind relay (companion/relay.py, MC-008): its limits at their real
values, the frames it forwards and the counters it keeps. Real sockets on 127.0.0.1 only."""

from __future__ import annotations

import asyncio
import json

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from fabric_desktop.companion import relay as R
from fabric_desktop.companion import ws

from test_companion_relay import KEY, Client, PCKey, PhoneKey, b64, relayed  # noqa: E402 - the relay tests' helpers


class _Peer:
    def close(self) -> None:
        pass


class _Phone:
    def __init__(self, key_hash: str = "") -> None:
        self.peer, self.key_hash = _Peer(), key_hash


async def _refused_at_once(port: int) -> bool:
    """True when the relay closes a new connection before it says anything."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        return await asyncio.wait_for(reader.read(100), 3) == b""
    finally:
        writer.close()


async def _ends(c: Client) -> bool:
    """True when the relay closes ``c`` within 3 s; False when it stays open (unlike Client.closed)."""
    try:
        while True:
            await c.recv(3)
    except (ConnectionError, asyncio.IncompleteReadError):
        return True
    except TimeoutError:
        return False


def test_the_limits_have_their_documented_values() -> None:
    assert (R.DEADLINE, R.IDLE, R.PER_IP, R.PER_KEY) == (5.0, 300.0, 30, 10)
    assert (R.MAX_UNAUTHENTICATED, R.MAX_PCS, R.MAX_PHONES, R.MAX_LIST) == (64, 1000, 16, 64)
    assert R.MAX_FRAME == 65544
    assert (R.DATA, R.OPEN, R.CLOSE, R.PHONES) == (0, 1, 2, 3)


def test_thirty_connections_a_minute_from_one_address() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        for _ in range(R.PER_IP):
            c = await Client.open(port)
            c.close()
        assert await _refused_at_once(port)
        assert relay.stats["refused"] >= 1

    relayed(body)


def test_ten_connections_a_minute_per_phone_key() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        phone, pc = PhoneKey(), PCKey()
        for _ in range(R.PER_KEY):
            c, answer = await phone.connect(port, pc.id)
            assert answer == {"t": "error", "code": "pc_offline"}
            c.close()
        c, answer = await phone.connect(port, pc.id)
        assert answer == {"t": "error", "code": "rate_limited"}

    relayed(body)


@pytest.mark.parametrize(("waiting", "refused"), [(R.MAX_UNAUTHENTICATED - 1, False), (R.MAX_UNAUTHENTICATED, True)])
def test_at_most_sixty_four_connections_wait_to_sign_in(waiting: int, refused: bool) -> None:
    async def body(relay: R.Relay, port: int) -> None:
        relay._unauthenticated = waiting
        if refused:
            assert await _refused_at_once(port)
            assert relay.stats["refused"] == 1
        else:
            c = await Client.open(port)
            assert (await c.recv_json())["t"] == "challenge"
            c.close()

    relayed(body)


@pytest.mark.parametrize(("others", "want"), [(R.MAX_PCS - 1, "ready"), (R.MAX_PCS, "error")])
def test_at_most_a_thousand_pcs(others: int, want: str) -> None:
    async def body(relay: R.Relay, port: int) -> None:
        for i in range(others):
            relay.pcs[f"{i:064x}"] = None  # type: ignore[assignment]
        link, answer = await PCKey().connect(port, [])
        assert answer["t"] == want
        if want == "error":
            assert answer["code"] == "busy"
        link.close()

    relayed(body)


@pytest.mark.parametrize(("others", "want"), [(R.MAX_PHONES - 1, "ready"), (R.MAX_PHONES, "error")])
def test_at_most_sixteen_phones_per_pc(others: int, want: str) -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, _ = await pc.connect(port, [phone.hash])
        for i in range(others):
            relay.pcs[pc.id].channels[10_000 + i] = _Phone(phone.hash)  # type: ignore[assignment]
        p, answer = await phone.connect(port, pc.id)
        assert answer["t"] == want
        if want == "error":
            assert answer["code"] == "busy"
        p.close()
        link.close()

    relayed(body)


def test_a_phone_list_holds_at_most_sixty_four_keys() -> None:
    keys = [f"{i:064x}" for i in range(R.MAX_LIST + 1)]
    assert R._phones(keys[:-1]) == set(keys[:-1])
    with pytest.raises(R.Refused):
        R._phones(keys)


def test_a_frame_of_exactly_the_limit_is_forwarded() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, _ = await pc.connect(port, [phone.hash])
        p, _ = await phone.connect(port, pc.id)
        channel = int.from_bytes((await link.recv())[1:9], "big")
        payload = b"y" * R.MAX_FRAME
        await p.send(payload)
        assert await link.recv() == R.pc_frame(R.DATA, channel, payload)

    relayed(body)


@pytest.mark.parametrize("text", [None, 5, b"AAAA", "A" * 204, "A" * 200 + "!", "AAAé"])
def test_unb64_refuses_what_isnt_short_ascii_text(text: object) -> None:
    with pytest.raises(R.Refused) as caught:
        R.unb64(text)
    assert caught.value.code == "invalid"


def test_unb64_reads_up_to_two_hundred_characters_of_any_size_unless_one_is_asked() -> None:
    assert R.unb64("A" * 200) == bytes(150)
    assert R.unb64(b64(b"abc")) == b"abc"
    assert R.unb64(b64(bytes(32)), 32) == bytes(32)
    for wrong in (31, 33):
        with pytest.raises(R.Refused):
            R.unb64(b64(bytes(32)), wrong)


def test_unb64_refuses_text_that_isnt_base64() -> None:
    with pytest.raises(R.Refused) as caught:
        R.unb64("A")
    assert caught.value.code == "invalid"


@pytest.mark.parametrize("value", [None, "0" * 64, {"0" * 64: 1}, [5], ["0" * 63], ["0" * 65], ["A" * 64], ["g" * 64]])
def test_a_phone_list_is_a_list_of_lowercase_sha256_hex(value: object) -> None:
    with pytest.raises(R.Refused) as caught:
        R._phones(value)
    assert caught.value.code == "invalid"
    assert R._phones(["0123456789abcdef" * 4, "0123456789abcdef" * 4]) == {"0123456789abcdef" * 4}


def test_the_command_line_never_listens_on_every_address(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[object] = []

    def fake_run(coro: object) -> None:
        ran.append(coro)
        coro.close()  # type: ignore[attr-defined]

    monkeypatch.setattr(R.asyncio, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["relay", "--host", "0.0.0.0"])  # noqa: S104 - refused, never bound
    with pytest.raises(SystemExit) as stopped:
        R.main()
    assert stopped.value.code == 2 and ran == []
    monkeypatch.setattr("sys.argv", ["relay", "--host", "127.0.0.1", "--port", "0"])
    R.main()
    assert len(ran) == 1


def test_the_byte_counter_counts_what_went_each_way() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        c = await Client.open(port)
        challenge = await c.recv()
        await c.send(b"[]")
        error = await c.recv()
        assert json.loads(error) == {"t": "error", "code": "invalid"}
        assert await c.closed()
        assert relay.stats["bytes"] == len(challenge) + 2 + len(error)
        assert relay.stats["refused"] == 1 and relay._unauthenticated == 0

    relayed(body)


def test_the_rate_window_is_sixty_seconds() -> None:
    now = [1000.0]
    relay = R.Relay(clock=lambda: now[0])
    table: dict = {}
    assert relay._rate(table, "k", 2) and relay._rate(table, "k", 2)
    assert relay._rate(table, "k", 2) is False
    now[0] += 60
    assert relay._rate(table, "k", 2) is False  # exactly a minute on: still counted
    now[0] += 0.5
    assert relay._rate(table, "k", 2)
    assert list(table["k"]) == [1060.5]
    assert relay._rate(table, "other", 1) is True and relay._rate(table, "other", 1) is False


def test_channels_are_numbered_from_one() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, _ = await pc.connect(port, [phone.hash])
        first, _ = await phone.connect(port, pc.id)
        assert await link.recv() == R.pc_frame(R.OPEN, 1, bytes.fromhex(phone.hash))
        second, _ = await phone.connect(port, pc.id)
        assert await link.recv() == R.pc_frame(R.OPEN, 2, bytes.fromhex(phone.hash))
        assert relay.stats["pcs"] == 1 and relay.stats["phones"] == 2

    relayed(body)


def test_a_pc_frame_needs_its_nine_byte_header() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, _ = await pc.connect(port, [phone.hash])
        p, _ = await phone.connect(port, pc.id)
        channel = int.from_bytes((await link.recv())[1:9], "big")
        await link.send(R.pc_frame(R.DATA, channel))  # exactly nine bytes: an empty message
        assert await p.recv() == b""
        await link.send(R.pc_frame(R.DATA, channel)[:8])
        assert await link.closed() and await p.closed()  # the link is closed before an error could be sent
        assert relay.pcs == {} and relay.stats["refused"] >= 1

    relayed(body)


def test_a_pc_frame_of_an_unknown_kind_ends_the_link() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        link, _ = await PCKey().connect(port, [])
        await link.send(R.pc_frame(4, 1, b"x"))
        assert await link.closed()
        assert relay.pcs == {} and relay.stats["refused"] == 1

    relayed(body)


def test_a_new_phone_list_keeps_the_phones_still_on_it() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, kept, dropped = PCKey(), PhoneKey(), PhoneKey()
        link, _ = await pc.connect(port, [kept.hash, dropped.hash])
        a, _ = await kept.connect(port, pc.id)
        ch_a = int.from_bytes((await link.recv())[1:9], "big")
        b, _ = await dropped.connect(port, pc.id)
        await link.recv()
        await link.send(R.pc_frame(R.PHONES, 0, json.dumps({"phones": [kept.hash]}).encode()))
        assert await b.closed()
        await link.send(R.pc_frame(R.DATA, ch_a, b"still here"))
        assert await a.recv() == b"still here"
        assert list(relay.pcs[pc.id].channels) == [ch_a]
        assert relay.pcs[pc.id].phones == {kept.hash}

    relayed(body)


def test_a_phone_that_leaves_is_reported_to_its_pc_once() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, _ = await pc.connect(port, [phone.hash])
        p, _ = await phone.connect(port, pc.id)
        channel = int.from_bytes((await link.recv())[1:9], "big")
        await link.send(R.pc_frame(R.CLOSE, channel + 7))  # no such phone: nothing happens
        await link.send(R.pc_frame(R.CLOSE, channel))  # the PC drops it: no close comes back
        assert await _ends(p)
        await link.send(R.pc_frame(R.DATA, channel, b"late"))
        with pytest.raises(TimeoutError):
            await link.recv(0.5)
        assert relay.pcs[pc.id].channels == {}

    relayed(body)


@pytest.mark.parametrize("rid", ["a" * 63, "a" * 65, 7])
def test_a_phone_names_its_pc_by_a_sixty_four_character_id(rid: object) -> None:
    async def body(relay: R.Relay, port: int) -> None:
        phone = PhoneKey()
        c = await Client.open(port)
        challenge = R.unb64((await c.recv_json())["c"])
        signed = str(rid).encode() + b"|" + challenge
        sig = phone.key.sign(b"kfrelay:phone|" + signed, ec.ECDSA(hashes.SHA256()))
        await c.send_json({"role": "phone", "pc": rid, "key": b64(phone.public), "sig": b64(sig)})
        assert await c.recv_json() == {"t": "error", "code": "invalid"}

    relayed(body)


def test_the_command_line_serves_until_stopped_and_prints_counts(monkeypatch: pytest.MonkeyPatch,
                                                                 capsys: pytest.CaptureFixture[str]) -> None:
    class Stop(Exception):
        pass

    naps: list[float] = []

    async def nap(seconds: float) -> None:
        naps.append(seconds)
        if len(naps) > 1:
            raise Stop

    monkeypatch.setattr(R.asyncio, "sleep", nap)
    monkeypatch.setattr("sys.argv", ["relay", "--host", "127.0.0.1", "--port", "0"])
    with pytest.raises(Stop):
        R.main()
    out = capsys.readouterr().out.splitlines()
    assert naps == [60, 60]
    assert out == ["relay listening on 127.0.0.1:0/v1/relay", "pcs=0 pcs=0 phones=0 refused=0 bytes=0"]


def test_a_frame_that_breaks_the_websocket_rules_is_refused_as_invalid() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        c = await Client.open(port)
        await c.recv_json()
        c.writer.write(ws.encode(ws.OP_BINARY, b"[]"))  # not masked, as a client's frame must be
        await c.writer.drain()
        assert await c.recv_json() == {"t": "error", "code": "invalid"}
        assert await c.closed()

    relayed(body)


def test_a_ping_is_answered_and_a_close_ends_the_wait() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        c = await Client.open(port)
        await c.recv_json()
        c.writer.write(ws.client_frame(ws.OP_PING, b"are you there"))
        await c.writer.drain()
        assert await c.recv() == b"are you there"
        assert c.buffer == b"" and relay.stats["refused"] == 0
        c.writer.write(ws.client_frame(ws.OP_CLOSE, b""))
        await c.writer.drain()
        assert await c.recv_json() == {"t": "error", "code": "closed"}
        assert await c.closed()

    relayed(body)


def test_a_signed_in_peer_no_longer_counts_as_waiting() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        waiting = await Client.open(port)
        await waiting.recv_json()
        assert relay._unauthenticated == 1
        link, _ = await pc.connect(port, [phone.hash])
        p, _ = await phone.connect(port, pc.id)
        assert relay._unauthenticated == 1
        waiting.close()
        assert await link.recv()
        p.close()
        assert await link.recv() == R.pc_frame(R.CLOSE, 1)
        link.close()
        assert await link.closed()
        await asyncio.sleep(0.3)  # every connection's own clean-up has run
        assert relay.pcs == {} and relay._unauthenticated == 0

    relayed(body)


def test_a_phone_whose_channel_is_gone_sends_nothing_more() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, _ = await pc.connect(port, [phone.hash])
        p, _ = await phone.connect(port, pc.id)
        channel = int.from_bytes((await link.recv())[1:9], "big")
        relay.pcs[pc.id].channels.pop(channel)  # as a drop does, before the phone's socket is closed
        await p.send(b"late")
        assert await p.closed()
        with pytest.raises(TimeoutError):
            await link.recv(0.5)

    relayed(body)


class _Writer:
    def __init__(self, peer: object) -> None:
        self.peer, self.closed, self.written = peer, False, b""

    def get_extra_info(self, name: str) -> object:
        return self.peer if name == "peername" else None

    def write(self, data: bytes) -> None:
        self.written += data

    async def drain(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


def _accept(relay: R.Relay, peer: object) -> _Writer:
    async def go() -> _Writer:
        reader = asyncio.StreamReader()
        reader.feed_eof()
        writer = _Writer(peer)
        await relay.accept(reader, writer)  # type: ignore[arg-type]
        return writer
    return asyncio.run(go())


def test_connections_are_counted_per_address_not_per_port() -> None:
    relay = R.Relay(clock=lambda: 100.0)
    for port in range(R.PER_IP):
        _accept(relay, ("10.0.0.1", 40000 + port))
    assert relay.stats["refused"] == 0 and set(relay._ips) == {"10.0.0.1"}
    refused = _accept(relay, ("10.0.0.1", 50000))
    assert relay.stats["refused"] == 1 and refused.written == b""
    other = _accept(relay, ("10.0.0.2", 50000))
    assert relay.stats["refused"] == 1 and other.written == ws.REFUSED  # let in: no upgrade came
    _accept(relay, None)
    assert "?" in relay._ips


def test_the_command_line_needs_a_host_and_listens_on_51516(monkeypatch: pytest.MonkeyPatch) -> None:
    class Stop(Exception):
        pass

    served: list[tuple[str, int]] = []

    async def serve(self: R.Relay, host: str, port: int) -> None:
        served.append((host, port))
        raise Stop

    monkeypatch.setattr(R.Relay, "serve", serve)
    monkeypatch.setattr("sys.argv", ["relay"])
    with pytest.raises(SystemExit) as stopped:
        R.main()
    assert stopped.value.code == 2 and served == []
    monkeypatch.setattr("sys.argv", ["relay", "--host", "127.0.0.1"])
    with pytest.raises(Stop):
        R.main()
    assert served == [("127.0.0.1", 51516)]


def test_a_phone_frame_one_byte_past_the_limit_is_refused_as_too_large() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        pc, phone = PCKey(), PhoneKey()
        link, _ = await pc.connect(port, [phone.hash])
        p, _ = await phone.connect(port, pc.id)
        channel = int.from_bytes((await link.recv())[1:9], "big")
        await p.send(b"x" * 65545)
        assert await p.recv_json() == {"t": "error", "code": "too_large"}
        assert await _ends(p)
        assert await link.recv() == R.pc_frame(R.CLOSE, channel)

    relayed(body)


@pytest.mark.parametrize(("size", "code"), [(8192, "bad_signature"), (8193, "invalid")])
def test_a_hello_is_read_up_to_8192_bytes(size: int, code: str) -> None:
    async def body(relay: R.Relay, port: int) -> None:
        c = await Client.open(port)
        await c.recv_json()
        pc = PCKey()
        hello = {"role": "pc", "key": b64(pc.public), "sig": b64(pc.key.sign(b"not the challenge")), "pad": ""}
        hello["pad"] = "p" * (size - len(json.dumps(hello).encode()))
        raw = json.dumps(hello).encode()
        assert len(raw) == size
        await c.send(raw)
        assert await c.recv_json() == {"t": "error", "code": code}

    relayed(body)


def test_an_upgrade_of_up_to_eight_kilobytes_is_read() -> None:
    async def body(relay: R.Relay, port: int) -> None:
        start = (f"GET {R.PATH} HTTP/1.1\r\nHost: x\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n"
                 f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {KEY}\r\nX-Pad: ")
        head = (start + "a" * (8192 - len(start) - 4) + "\r\n\r\n").encode()
        assert len(head) == 8192
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(head)
        assert b" 101 " in await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 3)
        writer.close()

    relayed(body)


def test_the_rate_tables_keep_every_address_ever_seen() -> None:
    """Today's behaviour, not the intended one (see batch 639, "Bugs found"): a table past 4,096
    entries is meant to lose its empty ones, but `_rate` never leaves an entry empty, so an address
    or phone key seen once stays for good."""
    now = [0.0]
    relay = R.Relay(clock=lambda: now[0])
    table: dict = {}
    for i in range(4100):
        relay._rate(table, f"10.{i // 256}.{i % 256}.1", R.PER_IP)
    now[0] = 3600.0
    assert relay._rate(table, "10.99.0.1", R.PER_IP) is True
    assert len(table) == 4101 and all(table.values())
