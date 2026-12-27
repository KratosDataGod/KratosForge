"""Spark's aes_encrypt, aes_decrypt and try_aes_decrypt, as Spark 3.5 and Databricks SQL run them (WR-330).

``register`` adds __kf_aes to a DuckDB connection, and spark_builtins_sql writes each call as it. The value,
key, IV and AAD go in as hex of their bytes (text as its UTF-8 bytes), and the result comes back as hex.

Spark's rules (ExpressionImplUtils.aesInternal): the key is 16, 24 or 32 bytes. The mode is ECB, GCM or CBC,
GCM by default, and the padding goes with it: PKCS for ECB and CBC, NONE for GCM (DEFAULT picks that one).
GCM writes a 12-byte IV, the ciphertext and a 16-byte tag; CBC writes a 16-byte IV and the ciphertext; ECB
writes the ciphertext alone. An IV that isn't given is random, so GCM and CBC give other bytes each time, as
in Spark. Only GCM takes AAD, and ECB takes no IV. Any other choice stops with Spark's error class.

Nothing here reads or writes a file, and no key, value or IV is put in an error message.
"""

from __future__ import annotations

import os
from typing import Any

_KEY_LENGTHS = (16, 24, 32)
_PADDING = {"ECB": "PKCS", "GCM": "NONE", "CBC": "PKCS"}  # the one padding each mode takes
_IV_LENGTH = {"GCM": 12, "CBC": 16}
_TAG = 16


class AesError(ValueError):
    """A Spark error class for aes_encrypt or aes_decrypt; try_aes_decrypt gives NULL for it."""


def _cut(text: str) -> str:
    """A mode or padding as an error repeats it: both can be column values, so a long one is cut."""
    return text if len(text) <= 20 else text[:20] + "…"


def _mode(mode: str, padding: str) -> str:
    mode, padding = mode.upper(), padding.upper()
    if mode not in _PADDING or padding not in ("DEFAULT", _PADDING[mode]):
        raise AesError(f"[UNSUPPORTED_FEATURE.AES_MODE] AES-{_cut(mode)} with the padding {_cut(padding)} isn't "
                       "supported: "
                       "use ECB or CBC with PKCS, or GCM with NONE (DEFAULT picks the right one).")
    return mode


def _key(key: bytes, function: str) -> bytes:
    if len(key) not in _KEY_LENGTHS:
        raise AesError(f"[INVALID_PARAMETER_VALUE.AES_KEY_LENGTH] {function}() takes a key of 16, 24 or 32 "
                       f"bytes, not {len(key)}.")
    return key


def encrypt(data: bytes, key: bytes, mode: str = "GCM", padding: str = "DEFAULT", iv: bytes = b"",
            aad: bytes = b"") -> bytes:
    """aes_encrypt(data, key, mode, padding, iv, aad)'s bytes."""
    from cryptography.hazmat.primitives import padding as pad
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key, mode = _key(key, "aes_encrypt"), _mode(mode, padding)
    if mode == "ECB" and iv:
        raise AesError("[INVALID_PARAMETER_VALUE.AES_IV] aes_encrypt() takes no IV in ECB mode.")
    if mode != "GCM" and aad:
        raise AesError(f"[UNSUPPORTED_FEATURE.AES_MODE_AAD] aes_encrypt() takes AAD only in GCM mode, not {mode}.")
    if mode in _IV_LENGTH:
        if iv and len(iv) != _IV_LENGTH[mode]:
            raise AesError(f"[INVALID_PARAMETER_VALUE.AES_IV] aes_encrypt() takes a {_IV_LENGTH[mode]}-byte IV in "
                           f"{mode} mode, not {len(iv)} bytes.")
        iv = iv or os.urandom(_IV_LENGTH[mode])
    if mode == "GCM":
        return iv + AESGCM(key).encrypt(iv, data, aad or None)
    padder = pad.PKCS7(128).padder()
    padded = padder.update(data) + padder.finalize()
    # ECB is the caller's choice here, as in Spark: it is what the query asked for, not a choice made for it
    worker = Cipher(algorithms.AES(key), modes.ECB() if mode == "ECB" else modes.CBC(iv)).encryptor()  # noqa: S305
    return iv + worker.update(padded) + worker.finalize()


def decrypt(data: bytes, key: bytes, mode: str = "GCM", padding: str = "DEFAULT", aad: bytes = b"") -> bytes:
    """aes_decrypt(data, key, mode, padding, aad)'s bytes. Bytes that don't decrypt with the key stop with
    INVALID_PARAMETER_VALUE.AES_CRYPTO_ERROR, as in Spark."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives import padding as pad
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key, mode = _key(key, "aes_decrypt"), _mode(mode, padding)
    if mode != "GCM" and aad:
        raise AesError(f"[UNSUPPORTED_FEATURE.AES_MODE_AAD] aes_decrypt() takes AAD only in GCM mode, not {mode}.")
    failed = AesError("[INVALID_PARAMETER_VALUE.AES_CRYPTO_ERROR] aes_decrypt() couldn't decrypt the value with "
                      "this key, mode and padding.")
    try:
        if mode == "GCM":
            if len(data) < _IV_LENGTH["GCM"] + _TAG:
                raise failed
            return AESGCM(key).decrypt(data[:12], data[12:], aad or None)
        iv = data[:16] if mode == "CBC" else b""
        body = data[len(iv):]
        if not body or len(body) % 16 or (mode == "CBC" and len(iv) != 16):
            raise failed
        worker = Cipher(algorithms.AES(key), modes.ECB() if mode == "ECB" else modes.CBC(iv)).decryptor()  # noqa: S305
        padded = worker.update(body) + worker.finalize()
        unpadder = pad.PKCS7(128).unpadder()
        return unpadder.update(padded) + unpadder.finalize()
    except (InvalidTag, ValueError) as exc:
        if isinstance(exc, AesError):
            raise
        raise failed from None


def aes(operation: str | None, data_hex: str | None, key_hex: str | None, mode: str | None, padding: str | None,
        iv_hex: str | None, aad_hex: str | None) -> str | None:
    """__kf_aes: ``operation`` is encrypt, decrypt or try_decrypt. NULL in any argument gives NULL, as in Spark;
    try_decrypt gives NULL where decrypt stops."""
    if None in (operation, data_hex, key_hex, mode, padding, iv_hex, aad_hex):
        return None
    data, key = bytes.fromhex(data_hex or ""), bytes.fromhex(key_hex or "")
    iv, aad = bytes.fromhex(iv_hex or ""), bytes.fromhex(aad_hex or "")
    if operation == "encrypt":
        return encrypt(data, key, mode or "", padding or "", iv, aad).hex()
    try:
        return decrypt(data, key, mode or "", padding or "", aad).hex()
    except AesError:
        if operation == "try_decrypt":
            return None
        raise


def register(con: Any) -> None:
    """Add __kf_aes to DuckDB connection ``con``. It has side effects (a random IV), so DuckDB calls it for
    every row and doesn't fold a call on literals into one value."""
    from duckdb.sqltypes import VARCHAR
    con.create_function("__kf_aes", aes, [VARCHAR] * 7, VARCHAR, null_handling="special", side_effects=True)
