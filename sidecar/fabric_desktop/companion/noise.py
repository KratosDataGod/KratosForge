"""The Noise protocol (revision 34) for the mobile companion's channel (MC-002, MC-ADR-002).

Two handshakes, both with Curve25519, ChaCha20-Poly1305 and SHA-256:

    Noise_XXpsk3_25519_ChaChaPoly_SHA256   pairing: the PSK is the QR code's one-time secret,
                                           so only a phone that saw the code can finish it
    Noise_KK_25519_ChaChaPoly_SHA256       reconnecting: each side already knows the other's key

Written on ``cryptography`` (already one of the engine's packages) to the specification at
https://noiseprotocol.org/noise.html, sections 4 and 5. It is checked against test vectors made by
cacophony, a reference implementation (tests/fixtures/noise_vectors.json), message by message and
for the handshake hash, so a byte that differs from the reference fails a test.

Nothing here touches the network or a file. A ``Session`` is what a finished handshake gives:
two cipher states with implicit counters, so a message repeated, dropped or reordered fails to
decrypt and the caller closes the connection.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass, field

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

DHLEN = 32
HASHLEN = 32
TAGLEN = 16
MAX_MESSAGE = 65535
MAX_NONCE = 2**64 - 1  # reserved by the specification (Rekey uses it)
XX_PSK3 = "Noise_XXpsk3_25519_ChaChaPoly_SHA256"
KK = "Noise_KK_25519_ChaChaPoly_SHA256"

# Message patterns, as tuples of tokens per message, and pre-messages (initiator's, responder's).
PATTERNS: dict[str, tuple[tuple[tuple[str, ...], ...], tuple[tuple[str, ...], tuple[str, ...]]]] = {
    XX_PSK3: ((("e",), ("e", "ee", "s", "es"), ("s", "se", "psk")), ((), ())),
    KK: ((("e", "es", "ss"), ("e", "ee", "se")), (("s",), ("s",))),
}


class NoiseError(Exception):
    """A handshake or message that can't be accepted. The connection must be closed."""


@dataclass(frozen=True)
class KeyPair:
    private: bytes
    public: bytes

    @staticmethod
    def generate() -> KeyPair:
        return KeyPair.from_private(X25519PrivateKey.generate().private_bytes(Encoding.Raw, PrivateFormat.Raw,
                                                                               NoEncryption()))

    @staticmethod
    def from_private(private: bytes) -> KeyPair:
        if len(private) != DHLEN:
            raise ValueError("A Curve25519 private key is 32 bytes")
        key = X25519PrivateKey.from_private_bytes(private)
        return KeyPair(private, key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))


def dh(pair: KeyPair, public: bytes) -> bytes:
    try:
        out = X25519PrivateKey.from_private_bytes(pair.private).exchange(X25519PublicKey.from_public_bytes(public))
    except ValueError as exc:  # an all-zero result: a low-order point
        raise NoiseError("The other side sent an unusable key") from exc
    return out


def _hash(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def hkdf(chaining_key: bytes, ikm: bytes, outputs: int) -> tuple[bytes, ...]:
    temp = hmac.new(chaining_key, ikm, hashlib.sha256).digest()
    out1 = hmac.new(temp, b"\x01", hashlib.sha256).digest()
    out2 = hmac.new(temp, out1 + b"\x02", hashlib.sha256).digest()
    if outputs == 2:
        return out1, out2
    return out1, out2, hmac.new(temp, out2 + b"\x03", hashlib.sha256).digest()


def _nonce(n: int) -> bytes:
    return b"\x00\x00\x00\x00" + n.to_bytes(8, "little")


@dataclass
class CipherState:
    k: bytes | None = None
    n: int = 0

    def has_key(self) -> bool:
        return self.k is not None

    def encrypt(self, ad: bytes, plaintext: bytes) -> bytes:
        if self.k is None:
            return plaintext
        if self.n >= MAX_NONCE:
            raise NoiseError("This session has sent all the messages it may; connect again")
        out = ChaCha20Poly1305(self.k).encrypt(_nonce(self.n), plaintext, ad)
        self.n += 1
        return out

    def decrypt(self, ad: bytes, ciphertext: bytes) -> bytes:
        if self.k is None:
            return ciphertext
        if self.n >= MAX_NONCE:
            raise NoiseError("This session has received all the messages it may; connect again")
        try:
            out = ChaCha20Poly1305(self.k).decrypt(_nonce(self.n), ciphertext, ad)
        except InvalidTag:
            raise NoiseError("A message failed its check: changed, repeated, reordered or for another session") from None
        self.n += 1  # only after a message checks: a bad one doesn't move the counter
        return out

    def rekey(self) -> None:
        if self.k is None:
            return
        self.k = ChaCha20Poly1305(self.k).encrypt(_nonce(MAX_NONCE), bytes(32), b"")[:32]


@dataclass
class SymmetricState:
    h: bytes = b""
    ck: bytes = b""
    cipher: CipherState = field(default_factory=CipherState)

    @staticmethod
    def start(protocol_name: str) -> SymmetricState:
        name = protocol_name.encode("ascii")
        h = name.ljust(HASHLEN, b"\x00") if len(name) <= HASHLEN else _hash(name)
        return SymmetricState(h=h, ck=h)

    def mix_key(self, ikm: bytes) -> None:
        self.ck, temp = hkdf(self.ck, ikm, 2)
        self.cipher = CipherState(temp[:32])

    def mix_hash(self, data: bytes) -> None:
        self.h = _hash(self.h + data)

    def mix_key_and_hash(self, ikm: bytes) -> None:
        self.ck, temp_h, temp_k = hkdf(self.ck, ikm, 3)
        self.mix_hash(temp_h)
        self.cipher = CipherState(temp_k[:32])

    def encrypt_and_hash(self, plaintext: bytes) -> bytes:
        out = self.cipher.encrypt(self.h, plaintext)
        self.mix_hash(out)
        return out

    def decrypt_and_hash(self, ciphertext: bytes) -> bytes:
        out = self.cipher.decrypt(self.h, ciphertext)
        self.mix_hash(ciphertext)
        return out

    def split(self) -> tuple[CipherState, CipherState]:
        k1, k2 = hkdf(self.ck, b"", 2)
        return CipherState(k1[:32]), CipherState(k2[:32])


@dataclass
class Session:
    """A finished handshake: what this side sends with, what it receives with, and the handshake
    hash, which both sides share and which pairing turns into the code the person compares."""
    send: CipherState
    receive: CipherState
    handshake_hash: bytes
    remote_static: bytes

    def encrypt(self, plaintext: bytes, ad: bytes = b"") -> bytes:
        if len(plaintext) + TAGLEN > MAX_MESSAGE:
            raise NoiseError("A Noise message is at most 65,535 bytes")
        return self.send.encrypt(ad, plaintext)

    def decrypt(self, ciphertext: bytes, ad: bytes = b"") -> bytes:
        if len(ciphertext) > MAX_MESSAGE or len(ciphertext) < TAGLEN:
            raise NoiseError("A message has the wrong length")
        return self.receive.decrypt(ad, ciphertext)


class Handshake:
    """One side of a handshake. ``write`` and ``read`` take turns as the pattern says; once the last
    message is done, ``session`` is set.

    ``ephemeral`` is for the test vectors only: real handshakes make a new key each time."""

    def __init__(self, protocol: str, initiator: bool, static: KeyPair | None = None,
                 remote_static: bytes | None = None, psk: bytes | None = None, prologue: bytes = b"",
                 ephemeral: KeyPair | None = None):
        if protocol not in PATTERNS:
            raise ValueError(f"Unknown Noise protocol {protocol}")
        messages, (pre_i, pre_r) = PATTERNS[protocol]
        if static is None:
            raise ValueError("Both handshakes here need this side's static key")
        if pre_i and remote_static is None:
            raise ValueError("A KK handshake needs the other side's static key")
        if "psk" in protocol:
            if psk is None or len(psk) != 32:
                raise ValueError("The pairing secret is 32 bytes")
        self.protocol, self.initiator = protocol, initiator
        self.s: KeyPair = static
        self.e: KeyPair | None = ephemeral
        self.rs: bytes | None = remote_static
        self.re: bytes | None = None
        self.psk = psk
        self.messages = messages
        self.turn = 0
        self.session: Session | None = None
        self.state = SymmetricState.start(protocol)
        self.state.mix_hash(prologue)
        # Pre-messages: the initiator's first, then the responder's.
        for owner_is_initiator, tokens in ((True, pre_i), (False, pre_r)):
            for token in tokens:
                if token == "s":
                    mine = owner_is_initiator == initiator
                    key = self.s.public if mine else self.rs
                    assert key is not None  # checked above
                    self.state.mix_hash(key)

    @property
    def my_turn(self) -> bool:
        return (self.turn % 2 == 0) == self.initiator

    @property
    def done(self) -> bool:
        return self.session is not None

    def _dh(self, token: str) -> bytes:
        e, s, re, rs = self.e, self.s, self.re, self.rs
        if token == "ee":
            pair, public = e, re
        elif token == "ss":
            pair, public = s, rs
        elif token == "es":
            pair, public = (e, rs) if self.initiator else (s, re)
        else:  # se
            pair, public = (s, re) if self.initiator else (e, rs)
        if pair is None or public is None:
            raise NoiseError("The handshake is missing a key")
        return dh(pair, public)

    def write(self, payload: bytes = b"") -> bytes:
        if self.done or not self.my_turn:
            raise NoiseError("It isn't this side's turn to send a handshake message")
        out = b""
        for token in self.messages[self.turn]:
            if token == "e":
                if self.e is None:
                    self.e = KeyPair.generate()
                out += self.e.public
                self.state.mix_hash(self.e.public)
                if self.psk is not None:
                    self.state.mix_key(self.e.public)
            elif token == "s":
                out += self.state.encrypt_and_hash(self.s.public)
            elif token == "psk":
                assert self.psk is not None
                self.state.mix_key_and_hash(self.psk)
            else:
                self.state.mix_key(self._dh(token))
        out += self.state.encrypt_and_hash(payload)
        if len(out) > MAX_MESSAGE:
            raise NoiseError("A Noise message is at most 65,535 bytes")
        self._next()
        return out

    def read(self, message: bytes) -> bytes:
        if self.done or self.my_turn:
            raise NoiseError("It isn't the other side's turn to send a handshake message")
        if len(message) > MAX_MESSAGE:
            raise NoiseError("A Noise message is at most 65,535 bytes")
        rest = message
        for token in self.messages[self.turn]:
            if token == "e":
                if len(rest) < DHLEN:
                    raise NoiseError("A handshake message is too short")
                self.re, rest = rest[:DHLEN], rest[DHLEN:]
                self.state.mix_hash(self.re)
                if self.psk is not None:
                    self.state.mix_key(self.re)
            elif token == "s":
                size = DHLEN + (TAGLEN if self.state.cipher.has_key() else 0)
                if len(rest) < size:
                    raise NoiseError("A handshake message is too short")
                self.rs = self.state.decrypt_and_hash(rest[:size])
                rest = rest[size:]
            elif token == "psk":
                assert self.psk is not None
                self.state.mix_key_and_hash(self.psk)
            else:
                self.state.mix_key(self._dh(token))
        payload = self.state.decrypt_and_hash(rest)
        self._next()
        return payload

    def _next(self) -> None:
        self.turn += 1
        if self.turn == len(self.messages):
            c1, c2 = self.state.split()
            assert self.rs is not None
            send, receive = (c1, c2) if self.initiator else (c2, c1)
            self.session = Session(send, receive, self.state.h, self.rs)
