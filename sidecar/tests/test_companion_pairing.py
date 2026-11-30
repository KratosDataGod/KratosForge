"""Pairing a phone by QR code (MC-002): single use, expiry, the code match and the device's keys."""

from __future__ import annotations

import json
from typing import Any

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from fabric_desktop.companion import noise, pairing


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


class Phone:
    """What the phone app does, written with the same modules (MC-007 does it in TypeScript)."""

    def __init__(self, qr: str, name: str = "Pixel 9", secret: bytes | None = None):
        self.code = pairing.parse_qr(qr)
        self.static = noise.KeyPair.generate()
        self.monitor = ec.generate_private_key(ec.SECP256R1())
        self.operational = ec.generate_private_key(ec.SECP256R1())
        self.name = name
        self.hs = noise.Handshake(noise.XX_PSK3, True, self.static, psk=secret or self.code["k"],
                                  prologue=pairing.prologue(self.code["id"], self.code["pc"]))

    def hello(self, **change: Any) -> bytes:
        pub = lambda k: pairing.b64(k.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))  # noqa: E731
        body = {"name": self.name, "platform": "android", "monitor_key": pub(self.monitor),
                "operational_key": pub(self.operational),
                "signature": pairing.b64(self.monitor.sign(pairing.device_statement(self.static.public, self.code["id"]),
                                                           ec.ECDSA(hashes.SHA256())))}
        return json.dumps(body | change).encode()

    def pair(self, pc: pairing.Pairings, **change: Any) -> str:
        second = pc.first(self.code["id"], self.hs.write())
        self.hs.read(second)
        if self.hs.rs != self.code["pc"]:
            raise AssertionError("the PC isn't the one in the QR code")
        return pc.third(self.code["id"], self.hs.write(self.hello(**change)))

    @property
    def shown_code(self) -> str:
        assert self.hs.session
        return pairing.code(self.hs.session.handshake_hash)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def pc(clock: Clock) -> pairing.Pairings:
    return pairing.Pairings(noise.KeyPair.generate(), clock)


def test_a_phone_pairs_and_both_screens_show_the_same_code(pc: pairing.Pairings) -> None:
    req = pc.new(["192.168.1.20:51515"])
    phone = Phone(req["qr"])
    code = phone.pair(pc)
    assert len(code) == 6 and code.isdigit() and code == phone.shown_code
    assert pc.waiting() == [{"id": req["id"], "name": "Pixel 9", "platform": "android", "code": code, "expires_in": 120}]
    device = pc.decide(req["id"], True)
    assert device and device["grant"] == "monitor" and device["device_id"].startswith("dv_")
    assert device["noise_key"] == phone.static.public
    assert pc.state(req["id"]) == "paired" and pc.waiting() == []
    assert pc.session(req["id"]) is not None and pc.session(req["id"]) is None  # handed over once


def test_the_qr_holds_only_a_one_time_secret_and_public_parts(pc: pairing.Pairings) -> None:
    req = pc.new(["192.168.1.20:51515", "[fd00::5]:51515"])
    q = pairing.parse_qr(req["qr"])
    assert q["pc"] == pc.pc.public and len(q["k"]) == 32 and q["a"] == ["192.168.1.20:51515", "[fd00::5]:51515"]
    assert pc.pc.private.hex() not in req["qr"] and pairing.b64(pc.pc.private) not in req["qr"]


def test_the_secret_works_once_even_when_the_first_try_fails(pc: pairing.Pairings) -> None:
    req = pc.new([])
    wrong = Phone(req["qr"], secret=b"\x01" * 32)
    with pytest.raises(pairing.PairingError) as bad:
        wrong.pair(pc)
    assert bad.value.code == "handshake" and pc.state(req["id"]) == "failed"
    with pytest.raises(pairing.PairingError) as again:
        Phone(req["qr"]).pair(pc)
    assert again.value.code == "used"


def test_a_second_phone_with_the_same_code_is_refused(pc: pairing.Pairings) -> None:
    req = pc.new([])
    Phone(req["qr"]).pair(pc)
    with pytest.raises(pairing.PairingError) as second:
        Phone(req["qr"]).pair(pc)
    assert second.value.code == "used"


def test_the_first_message_burns_the_secret_even_before_the_handshake_ends(pc: pairing.Pairings) -> None:
    req = pc.new([])
    phone = Phone(req["qr"])
    pc.first(req["id"], phone.hs.write())
    assert pc._requests[req["id"]].secret == b""
    with pytest.raises(pairing.PairingError) as again:
        pc.first(req["id"], Phone(req["qr"]).hs.write())
    assert again.value.code == "used"


def test_a_code_expires_after_two_minutes(pc: pairing.Pairings, clock: Clock) -> None:
    req = pc.new([])
    clock.now += 121
    with pytest.raises(pairing.PairingError) as late:
        Phone(req["qr"]).pair(pc)
    assert late.value.code == "expired"


def test_an_unanswered_request_expires(pc: pairing.Pairings, clock: Clock) -> None:
    req = pc.new([])
    Phone(req["qr"]).pair(pc)
    clock.now += 121
    assert pc.waiting() == []
    with pytest.raises(pairing.PairingError):
        pc.decide(req["id"], True)


def test_at_most_three_wait(pc: pairing.Pairings, clock: Clock) -> None:
    for _ in range(3):
        pc.new([])
    with pytest.raises(pairing.PairingError) as busy:
        pc.new([])
    assert busy.value.code == "busy"
    clock.now += 121
    pc.new([])  # the old ones expired


def test_a_cancelled_request_cant_be_used(pc: pairing.Pairings) -> None:
    req = pc.new([])
    pc.cancel(req["id"])
    with pytest.raises(pairing.PairingError) as used:
        Phone(req["qr"]).pair(pc)
    assert used.value.code == "used"


def test_unknown_request(pc: pairing.Pairings) -> None:
    with pytest.raises(pairing.PairingError) as unknown:
        pc.first("pr_nope", b"x" * 32)
    assert unknown.value.code == "unknown"
    with pytest.raises(pairing.PairingError):
        pc.first(None, b"x")
    with pytest.raises(pairing.PairingError):
        pc.third("pr_nope", b"x")


def test_a_pc_in_the_middle_is_caught_by_the_phone(clock: Clock) -> None:
    """Someone who swaps the QR's PC key can't finish: the prologue names the key, so the real PC's
    handshake fails, and a fake PC's static key won't match what the phone scanned."""
    real = pairing.Pairings(noise.KeyPair.generate(), clock)
    fake = pairing.Pairings(noise.KeyPair.generate(), clock)
    req = real.new([])
    phone = Phone(req["qr"])
    fake._requests[req["id"]] = pairing.Request(req["id"], phone.code["k"], clock(), clock() + 120)
    with pytest.raises(pairing.PairingError) as caught:
        phone.pair(fake)
    assert caught.value.code == "handshake"


@pytest.mark.parametrize("change", [
    {"signature": pairing.b64(b"\x30\x06\x02\x01\x01\x02\x01\x01")},
    {"monitor_key": pairing.b64(b"\x04" + b"\x00" * 64)},
    {"operational_key": "!!"},
    {"monitor_key": None},
])
def test_device_keys_must_check_out(pc: pairing.Pairings, change: dict[str, Any]) -> None:
    req = pc.new([])
    with pytest.raises(pairing.PairingError) as bad:
        Phone(req["qr"]).pair(pc, **change)
    assert bad.value.code == "invalid" and pc.state(req["id"]) == "failed"


def test_a_signature_for_another_request_is_refused(pc: pairing.Pairings) -> None:
    req = pc.new([])
    phone = Phone(req["qr"])
    sig = phone.monitor.sign(pairing.device_statement(phone.static.public, "pr_other"), ec.ECDSA(hashes.SHA256()))
    with pytest.raises(pairing.PairingError):
        phone.pair(pc, signature=pairing.b64(sig))


def test_the_two_keys_must_differ(pc: pairing.Pairings) -> None:
    req = pc.new([])
    phone = Phone(req["qr"])
    phone.operational = phone.monitor
    with pytest.raises(pairing.PairingError):
        phone.pair(pc)


def test_a_hello_that_isnt_json_is_refused(pc: pairing.Pairings) -> None:
    req = pc.new([])
    phone = Phone(req["qr"])
    phone.hs.read(pc.first(req["id"], phone.hs.write()))
    with pytest.raises(pairing.PairingError):
        pc.third(req["id"], phone.hs.write(b"\xff not json"))


def test_names_are_cleaned_and_platform_checked(pc: pairing.Pairings) -> None:
    req = pc.new([])
    Phone(req["qr"], name="Evil\x1b[31m phone " + "x" * 100).pair(pc, platform="toaster")
    row = pc.waiting()[0]
    assert "\x1b" not in row["name"] and len(row["name"]) <= 60 and row["platform"] == "unknown"


def test_deny_and_grants(pc: pairing.Pairings) -> None:
    req = pc.new([])
    Phone(req["qr"]).pair(pc)
    with pytest.raises(ValueError):
        pc.decide(req["id"], True, grant="admin")
    assert pc.decide(req["id"], False) is None and pc.state(req["id"]) == "denied"
    assert pc.session(req["id"]) is None
    req2 = pc.new([])
    Phone(req2["qr"]).pair(pc)
    assert pc.decide(req2["id"], True, grant="monitor_and_run")["grant"] == "monitor_and_run"  # type: ignore[index]


@pytest.mark.parametrize("text", ["https://example.com", "kfpair:1?id=x", "kfpair:2?id=a&pc=a&k=a&x=1&a=",
                                  "kfpair:1?id=a&pc=AA&k=AA&x=1&a=", "kfpair:1?id=a&pc=a&k=a&x=1&a=&extra=1",
                                  "kfpair:1?" + "a" * 3000])
def test_bad_codes_are_refused(text: str) -> None:
    with pytest.raises((pairing.PairingError, ValueError)):
        pairing.parse_qr(text)


def test_code_is_six_digits_and_depends_on_the_hash() -> None:
    assert pairing.code(b"a" * 32) != pairing.code(b"b" * 32)
    assert all(len(pairing.code(bytes([i]) * 32)) == 6 for i in range(50))
