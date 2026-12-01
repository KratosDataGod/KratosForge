"""The companion's Noise handshakes (MC-002) against a reference implementation's test vectors.

tests/fixtures/noise_vectors.json is the XXpsk3 and KK entries of cacophony's published vectors
(https://github.com/haskell-cryptography/cacophony, vectors/cacophony.txt), unchanged. Every
handshake and transport message must match byte for byte, and so must the handshake hash.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from fabric_desktop.companion import noise

VECTORS = json.loads((Path(__file__).parent / "fixtures" / "noise_vectors.json").read_text(encoding="utf-8"))["vectors"]


def _key(hexed: str | None) -> noise.KeyPair | None:
    return noise.KeyPair.from_private(bytes.fromhex(hexed)) if hexed else None


def _pair(v: dict[str, Any]) -> tuple[noise.Handshake, noise.Handshake]:
    psk_i = bytes.fromhex(v["init_psks"][0]) if v.get("init_psks") else None
    psk_r = bytes.fromhex(v["resp_psks"][0]) if v.get("resp_psks") else None
    rs_i = bytes.fromhex(v["init_remote_static"]) if v.get("init_remote_static") else None
    rs_r = bytes.fromhex(v["resp_remote_static"]) if v.get("resp_remote_static") else None
    init = noise.Handshake(v["protocol_name"], True, _key(v["init_static"]), rs_i, psk_i,
                           bytes.fromhex(v["init_prologue"]), _key(v["init_ephemeral"]))
    resp = noise.Handshake(v["protocol_name"], False, _key(v["resp_static"]), rs_r, psk_r,
                           bytes.fromhex(v["resp_prologue"]), _key(v["resp_ephemeral"]))
    return init, resp


def test_the_vectors_cover_both_handshakes() -> None:
    assert sorted(v["protocol_name"] for v in VECTORS) == sorted([noise.KK, noise.XX_PSK3])


@pytest.mark.parametrize("v", VECTORS, ids=lambda v: v["protocol_name"])
def test_matches_the_reference_byte_for_byte(v: dict[str, Any]) -> None:
    init, resp = _pair(v)
    sender, receiver = init, resp
    for i, m in enumerate(v["messages"]):
        payload, expected = bytes.fromhex(m["payload"]), bytes.fromhex(m["ciphertext"])
        if not init.done:
            out = sender.write(payload)
            assert out == expected, f"handshake message {i}"
            assert receiver.read(out) == payload
        else:
            assert init.session and resp.session
            send = init.session if sender is init else resp.session
            recv = resp.session if sender is init else init.session
            out = send.encrypt(payload)
            assert out == expected, f"transport message {i}"
            assert recv.decrypt(out) == payload
        sender, receiver = receiver, sender
        if i == len(noise.PATTERNS[v["protocol_name"]][0]) - 1:
            assert init.done and resp.done
            assert init.session and resp.session
            assert init.session.handshake_hash == resp.session.handshake_hash == bytes.fromhex(v["handshake_hash"])


def _fresh(protocol: str, psk_i: bytes | None = None, psk_r: bytes | None = None, prologue_r: bytes = b"p",
           resp_known: bytes | None = None) -> tuple[noise.Handshake, noise.Handshake, noise.KeyPair, noise.KeyPair]:
    a, b = noise.KeyPair.generate(), noise.KeyPair.generate()
    if protocol == noise.KK:
        init = noise.Handshake(protocol, True, a, resp_known or b.public, prologue=b"p")
        resp = noise.Handshake(protocol, False, b, a.public, prologue=prologue_r)
    else:
        init = noise.Handshake(protocol, True, a, psk=psk_i or bytes(32), prologue=b"p")
        resp = noise.Handshake(protocol, False, b, psk=psk_r or bytes(32), prologue=prologue_r)
    return init, resp, a, b


def _run(init: noise.Handshake, resp: noise.Handshake) -> None:
    sender, receiver = init, resp
    while not init.done:
        receiver.read(sender.write(b"hi"))
        sender, receiver = receiver, sender


def test_pairing_with_the_wrong_secret_fails() -> None:
    init, resp, _, _ = _fresh(noise.XX_PSK3, psk_i=b"\x01" * 32, psk_r=b"\x02" * 32)
    resp.read(init.write())
    init.read(resp.write())
    with pytest.raises(noise.NoiseError):
        resp.read(init.write())


def test_pairing_learns_each_others_keys() -> None:
    init, resp, a, b = _fresh(noise.XX_PSK3, psk_i=b"\x07" * 32, psk_r=b"\x07" * 32)
    _run(init, resp)
    assert init.session and resp.session
    assert init.session.remote_static == b.public and resp.session.remote_static == a.public


def test_a_different_prologue_fails() -> None:
    """The prologue carries the pairing id and the PC key's fingerprint: a phone pairing against
    another code, or another PC, can't finish."""
    init, resp, _, _ = _fresh(noise.KK, prologue_r=b"other")
    with pytest.raises(noise.NoiseError):
        resp.read(init.write())


def test_reconnecting_to_a_pc_with_another_key_fails() -> None:
    impostor = noise.KeyPair.generate()
    init, resp, _, _ = _fresh(noise.KK, resp_known=impostor.public)
    with pytest.raises(noise.NoiseError):
        resp.read(init.write())


def test_a_replayed_or_reordered_message_fails_and_a_bad_one_doesnt_move_the_counter() -> None:
    init, resp, _, _ = _fresh(noise.KK)
    _run(init, resp)
    assert init.session and resp.session
    first, second = init.session.encrypt(b"one"), init.session.encrypt(b"two")
    with pytest.raises(noise.NoiseError):
        resp.session.decrypt(second)  # out of order
    assert resp.session.decrypt(first) == b"one"
    with pytest.raises(noise.NoiseError):
        resp.session.decrypt(first)  # replayed
    assert resp.session.decrypt(second) == b"two"


def test_a_changed_message_fails() -> None:
    init, resp, _, _ = _fresh(noise.KK)
    _run(init, resp)
    assert init.session and resp.session
    out = bytearray(init.session.encrypt(b"start item 1"))
    out[0] ^= 1
    with pytest.raises(noise.NoiseError):
        resp.session.decrypt(bytes(out))


def test_turns_and_lengths_are_enforced() -> None:
    init, resp, _, _ = _fresh(noise.KK)
    with pytest.raises(noise.NoiseError):
        resp.write()
    with pytest.raises(noise.NoiseError):
        init.read(b"x" * 48)
    with pytest.raises(noise.NoiseError):
        resp.read(b"short")
    with pytest.raises(noise.NoiseError):
        resp.read(b"x" * (noise.MAX_MESSAGE + 1))
    _run(init, resp)
    with pytest.raises(noise.NoiseError):
        init.write()
    assert init.session
    with pytest.raises(noise.NoiseError):
        init.session.encrypt(b"x" * noise.MAX_MESSAGE)
    with pytest.raises(noise.NoiseError):
        init.session.decrypt(b"x" * 3)
    with pytest.raises(noise.NoiseError, match="wrong length"):
        resp.session.decrypt(b"x" * (noise.MAX_MESSAGE + 1))  # refused before any decrypting
    assert resp.session.receive.n == 0


def test_a_low_order_key_is_refused() -> None:
    init, resp, _, _ = _fresh(noise.XX_PSK3)
    with pytest.raises(noise.NoiseError):
        resp.read(bytes(32) + b"\x00" * 16)  # e = the all-zero point: "ee" later gives zero


def test_setup_is_checked() -> None:
    k = noise.KeyPair.generate()
    with pytest.raises(ValueError):
        noise.Handshake("Noise_NN_25519_ChaChaPoly_SHA256", True, k)
    with pytest.raises(ValueError):
        noise.Handshake(noise.KK, True, k)
    with pytest.raises(ValueError):
        noise.Handshake(noise.XX_PSK3, True, k, psk=b"short")
    with pytest.raises(ValueError):
        noise.Handshake(noise.KK, True, None, k.public)
    with pytest.raises(ValueError):
        noise.KeyPair.from_private(b"x")


def test_rekey_changes_the_key_and_both_sides_follow() -> None:
    init, resp, _, _ = _fresh(noise.KK)
    _run(init, resp)
    assert init.session and resp.session
    before = init.session.send.k
    init.session.send.rekey()
    resp.session.receive.rekey()
    assert init.session.send.k != before
    assert resp.session.decrypt(init.session.encrypt(b"after")) == b"after"


def test_counter_limit() -> None:
    c = noise.CipherState(bytes(32), noise.MAX_NONCE)
    with pytest.raises(noise.NoiseError):
        c.encrypt(b"", b"x")
    with pytest.raises(noise.NoiseError):
        c.decrypt(b"", b"x" * 17)


def test_interop_with_another_implementation(monkeypatch: pytest.MonkeyPatch) -> None:
    """When the noiseprotocol package is installed (not one of the engine's packages), a handshake
    and messages both ways must work between it and this module."""
    np = pytest.importorskip("noise.connection")
    from cryptography.hazmat.primitives.asymmetric import x25519

    # noiseprotocol (last released 2020) hands newer cryptography a bytearray; give it bytes.
    original = x25519.X25519PublicKey.from_public_bytes
    monkeypatch.setattr(x25519.X25519PublicKey, "from_public_bytes", staticmethod(lambda data: original(bytes(data))))
    pc = noise.KeyPair.generate()
    other_static = noise.KeyPair.generate()
    theirs = np.NoiseConnection.from_name(noise.KK.encode())
    theirs.set_as_initiator()
    theirs.set_keypair_from_private_bytes(np.Keypair.STATIC, other_static.private)
    theirs.set_keypair_from_public_bytes(np.Keypair.REMOTE_STATIC, pc.public)
    theirs.set_prologue(b"kf")
    theirs.start_handshake()
    ours = noise.Handshake(noise.KK, False, pc, other_static.public, prologue=b"kf")
    assert ours.read(theirs.write_message(b"hello")) == b"hello"
    assert theirs.read_message(ours.write(b"welcome")) == b"welcome"
    assert theirs.handshake_finished and ours.session
    assert ours.session.decrypt(theirs.encrypt(b"from them")) == b"from them"
    assert theirs.decrypt(ours.session.encrypt(b"from us")) == b"from us"
    assert theirs.get_handshake_hash() == ours.session.handshake_hash
