"""Mutation tests for the companion's Noise handshakes (companion/noise.py, MC-002): the message
size limit at its edges, the cipher state with no key and at its last nonce, and which error a
short or broken handshake message gives."""

from __future__ import annotations

import dataclasses

import pytest
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

from fabric_desktop.companion import noise


def _kk() -> tuple[noise.Handshake, noise.Handshake]:
    a, b = noise.KeyPair.generate(), noise.KeyPair.generate()
    return (noise.Handshake(noise.KK, True, a, b.public, prologue=b"p"),
            noise.Handshake(noise.KK, False, b, a.public, prologue=b"p"))


def _xx() -> tuple[noise.Handshake, noise.Handshake]:
    a, b = noise.KeyPair.generate(), noise.KeyPair.generate()
    return (noise.Handshake(noise.XX_PSK3, True, a, psk=b"\x05" * 32, prologue=b"p"),
            noise.Handshake(noise.XX_PSK3, False, b, psk=b"\x05" * 32, prologue=b"p"))


def _sessions() -> tuple[noise.Session, noise.Session]:
    init, resp = _kk()
    resp.read(init.write())
    init.read(resp.write())
    assert init.session and resp.session
    return init.session, resp.session


def test_the_sizes_have_their_specified_values() -> None:
    assert (noise.DHLEN, noise.HASHLEN, noise.TAGLEN, noise.MAX_MESSAGE) == (32, 32, 16, 65535)
    assert noise.MAX_NONCE == 2**64 - 1


def test_a_transport_message_may_be_exactly_65535_bytes() -> None:
    mine, theirs = _sessions()
    out = mine.encrypt(b"x" * 65519)
    assert len(out) == 65535
    assert theirs.decrypt(out) == b"x" * 65519
    with pytest.raises(noise.NoiseError, match="at most 65,535"):
        mine.encrypt(b"x" * 65520)
    with pytest.raises(noise.NoiseError, match="wrong length"):
        theirs.decrypt(b"x" * 65536)


def test_an_empty_message_is_just_its_tag() -> None:
    mine, theirs = _sessions()
    out = mine.encrypt(b"")
    assert len(out) == 16 and theirs.decrypt(out) == b""
    with pytest.raises(noise.NoiseError, match="wrong length"):
        theirs.decrypt(b"x" * 15)


def test_a_handshake_message_may_be_exactly_65535_bytes() -> None:
    init, resp = _kk()
    out = init.write(b"y" * (65535 - 32 - 16))
    assert len(out) == 65535
    assert resp.read(out) == b"y" * (65535 - 32 - 16)
    init, resp = _kk()
    with pytest.raises(noise.NoiseError, match="at most 65,535"):
        init.write(b"y" * (65535 - 32 - 16 + 1))
    with pytest.raises(noise.NoiseError, match="at most 65,535"):
        resp.read(b"y" * 65536)


def test_a_key_pair_cant_be_changed() -> None:
    pair = noise.KeyPair.generate()
    with pytest.raises(dataclasses.FrozenInstanceError):
        pair.private = bytes(32)  # type: ignore[misc]


def test_a_private_key_of_the_wrong_size_says_so() -> None:
    with pytest.raises(ValueError, match="^A Curve25519 private key is 32 bytes$"):
        noise.KeyPair.from_private(b"x" * 31)


def test_a_low_order_point_is_an_unusable_key() -> None:
    with pytest.raises(noise.NoiseError, match="unusable key"):
        noise.dh(noise.KeyPair.generate(), bytes(32))


def test_a_cipher_state_without_a_key_passes_text_through() -> None:
    c = noise.CipherState()
    assert c.has_key() is False
    assert c.encrypt(b"ad", b"plain") == b"plain" and c.decrypt(b"ad", b"plain") == b"plain"
    assert c.n == 0
    c.rekey()
    assert c.k is None


def test_the_last_nonce_is_never_used_to_receive() -> None:
    key = bytes(range(32))
    sealed = ChaCha20Poly1305(key).encrypt(noise._nonce(noise.MAX_NONCE), b"late", b"")
    c = noise.CipherState(key, noise.MAX_NONCE)
    with pytest.raises(noise.NoiseError, match="received all"):
        c.decrypt(b"", sealed)
    with pytest.raises(noise.NoiseError, match="sent all"):
        c.encrypt(b"", b"late")
    one_before = noise.CipherState(key, noise.MAX_NONCE - 1)
    assert one_before.decrypt(b"", ChaCha20Poly1305(key).encrypt(noise._nonce(noise.MAX_NONCE - 1), b"ok", b"")) == b"ok"
    assert one_before.n == noise.MAX_NONCE


@pytest.mark.parametrize("token", ["ee", "es"])
def test_a_handshake_missing_one_key_says_so(token: str) -> None:
    init, _ = _kk()  # no ephemeral key yet, and none from the other side: "ee" lacks both, "es" only ours
    with pytest.raises(noise.NoiseError, match="missing a key"):
        init._dh(token)
    init.e = noise.KeyPair.generate()
    with pytest.raises(noise.NoiseError, match="missing a key"):
        init._dh("ee")  # ours is there now; theirs isn't


def test_a_first_message_of_just_a_key_fails_its_check_not_its_length() -> None:
    init, resp = _kk()
    with pytest.raises(noise.NoiseError, match="failed its check"):
        resp.read(init.write()[:32])
    init, resp = _kk()
    with pytest.raises(noise.NoiseError, match="too short"):
        resp.read(init.write()[:31])


def test_a_second_pairing_message_cut_inside_its_static_key_is_too_short() -> None:
    init, resp = _xx()
    resp.read(init.write())
    second = resp.write()
    assert len(second) == 32 + 48 + 16
    with pytest.raises(noise.NoiseError, match="too short"):
        init.read(second[:32 + 47])
    init, resp = _xx()
    resp.read(init.write())
    with pytest.raises(noise.NoiseError, match="failed its check"):
        init.read(resp.write()[:32 + 48])
