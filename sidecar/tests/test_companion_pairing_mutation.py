"""Mutation tests for pairing a phone by QR code (companion/pairing.py, MC-002): the code's limits at
their real values, when a request expires and is forgotten, and the small checks on what a phone sends."""

from __future__ import annotations

import json
from urllib.parse import urlencode

import pytest

from fabric_desktop.companion import noise, pairing

from test_companion_pairing import Clock, Phone  # noqa: E402 - the pairing tests' clock and phone


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def pc(clock: Clock) -> pairing.Pairings:
    return pairing.Pairings(noise.KeyPair.generate(), clock)


def _qr(**change: str) -> str:
    query = {"id": "pr_1", "pc": pairing.b64(bytes(32)), "k": pairing.b64(bytes(32)), "x": "1", "a": ""} | change
    return f"kfpair:1?{urlencode(query)}"


def test_the_limits_have_their_documented_values() -> None:
    assert (pairing.REQUEST_SECONDS, pairing.MAX_WAITING, pairing.MAX_ADDRESSES) == (120, 3, 8)


def test_a_code_carries_at_most_eight_addresses() -> None:
    addresses = [f"10.0.0.{i}:51515" for i in range(10)]
    text = pairing.qr_text("pr_1", bytes(32), bytes(32), 5.0, addresses)
    assert pairing.parse_qr(text)["a"] == addresses[:8]
    assert pairing.parse_qr(_qr(a=",".join(addresses)))["a"] == addresses[:8]


@pytest.mark.parametrize("text", [None, 5, "A" * 204, "A" * 200 + "!", "AAAé"])
def test_unb64_refuses_what_isnt_short_ascii_text(text: object) -> None:
    with pytest.raises(pairing.PairingError, match="isn't base64url") as caught:
        pairing.unb64(text)
    assert caught.value.code == "invalid"


def test_unb64_reads_two_hundred_characters_and_refuses_broken_base64() -> None:
    assert pairing.unb64("A" * 200) == bytes(150)
    with pytest.raises(pairing.PairingError, match="isn't base64url"):
        pairing.unb64("A")
    with pytest.raises(pairing.PairingError, match="wrong length"):
        pairing.unb64(pairing.b64(bytes(31)), 32)


def test_a_code_is_text_of_at_most_2048_characters() -> None:
    base = _qr(a="")
    pad = 2048 - len(base)
    exact = _qr(a="x" * pad)
    assert len(exact) == 2048 and pairing.parse_qr(exact)["a"] == ["x" * pad]
    with pytest.raises(pairing.PairingError, match="isn't a KratosForge pairing code"):
        pairing.parse_qr(_qr(a="x" * (pad + 1)))
    with pytest.raises(pairing.PairingError, match="isn't a KratosForge pairing code"):
        pairing.parse_qr(None)  # type: ignore[arg-type]
    with pytest.raises(pairing.PairingError, match="isn't a KratosForge pairing code"):
        pairing.parse_qr("kfpair:2?" + _qr().split("?", 1)[1])


def test_a_code_with_a_broken_part_is_refused() -> None:
    with pytest.raises(ValueError):
        pairing.parse_qr(_qr() + "&junk")


def test_a_code_expires_at_exactly_two_minutes(pc: pairing.Pairings, clock: Clock) -> None:
    req = pc.new([])
    clock.now += 120
    assert pc.state(req["id"]) == "expired"
    with pytest.raises(pairing.PairingError) as late:
        Phone(req["qr"]).pair(pc)
    assert late.value.code == "expired"


def test_an_ended_request_is_kept_four_minutes_then_forgotten(pc: pairing.Pairings, clock: Clock) -> None:
    req = pc.new([])
    pc.cancel(req["id"])
    clock.now += 240
    assert pc.state(req["id"]) == "cancelled"
    clock.now += 0.5
    assert pc.state(req["id"]) is None


def test_request_and_device_ids_have_sixteen_hex_digits(pc: pairing.Pairings) -> None:
    req = pc.new([])
    assert len(req["id"]) == 3 + 16 and req["id"].startswith("pr_")
    Phone(req["qr"]).pair(pc)
    device = pc.decide(req["id"], True)
    assert device is not None and len(device["device_id"]) == 3 + 16


def test_cancelling_or_asking_for_an_unknown_request_does_nothing(pc: pairing.Pairings) -> None:
    pc.cancel("pr_nope")
    assert pc.session("pr_nope") is None and pc.state("pr_nope") is None
    req = pc.new([])
    Phone(req["qr"]).pair(pc)
    pc.decide(req["id"], True)
    pc.cancel(req["id"])  # already answered: stays paired
    assert pc.state(req["id"]) == "paired"


@pytest.mark.parametrize(("size", "ok"), [(4096, True), (4097, False)])
def test_a_phones_hello_is_read_up_to_4096_bytes(pc: pairing.Pairings, size: int, ok: bool) -> None:
    req = pc.new([])
    phone = Phone(req["qr"])
    body = json.loads(phone.hello())
    body["pad"] = ""
    body["pad"] = "p" * (size - len(json.dumps(body).encode()))
    raw = json.dumps(body).encode()
    assert len(raw) == size
    phone.hs.read(pc.first(req["id"], phone.hs.write()))
    message = phone.hs.write(raw)
    if ok:
        assert len(pc.third(req["id"], message)) == 6
    else:
        with pytest.raises(pairing.PairingError, match="didn't say who it is"):
            pc.third(req["id"], message)


def test_the_time_left_to_answer_never_goes_below_nothing(pc: pairing.Pairings, clock: Clock) -> None:
    req = pc.new([])
    Phone(req["qr"]).pair(pc)
    clock.now += 119.5
    assert pc.waiting()[0]["expires_in"] == 0
