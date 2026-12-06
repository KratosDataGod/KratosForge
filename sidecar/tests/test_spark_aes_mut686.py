"""Mutation batch 686: spark_aes.py. A mode or padding an error repeats is shown whole up to 20 characters
and cut after that, and aes_decrypt refuses AAD outside GCM with its own error class before it tries the
bytes."""

from __future__ import annotations

import pytest

from fabric_desktop import spark_aes

KEY = bytes(range(16))


def test_a_short_mode_and_padding_are_repeated_as_given():
    with pytest.raises(spark_aes.AesError) as e:
        spark_aes.encrypt(b"x", KEY, "ofb", "none")
    assert str(e.value).startswith("[UNSUPPORTED_FEATURE.AES_MODE] AES-OFB with the padding NONE isn't supported")


def test_a_mode_of_20_characters_is_shown_whole_and_21_is_cut():
    twenty, twenty_one = "M" * 20, "M" * 21
    assert spark_aes._cut(twenty) == twenty
    assert spark_aes._cut(twenty_one) == "M" * 20 + "…"
    with pytest.raises(spark_aes.AesError) as e:
        spark_aes.encrypt(b"x", KEY, twenty_one, "P" * 20)
    assert f"AES-{'M' * 20}… with the padding {'P' * 20} isn't" in str(e.value)


@pytest.mark.parametrize("mode", ["ECB", "CBC"])
def test_decrypt_refuses_aad_outside_gcm_before_trying_the_bytes(mode):
    data = spark_aes.encrypt(b"secret value", KEY, mode, "PKCS")
    assert spark_aes.decrypt(data, KEY, mode, "PKCS") == b"secret value"
    with pytest.raises(spark_aes.AesError, match=r"^\[UNSUPPORTED_FEATURE\.AES_MODE_AAD\] aes_decrypt\(\) takes AAD "
                                                 f"only in GCM mode, not {mode}\\.$"):
        spark_aes.decrypt(data, KEY, mode, "PKCS", aad=b"context")
    # try_aes_decrypt gives NULL for it, as for any other error class
    assert spark_aes.aes("try_decrypt", data.hex(), KEY.hex(), mode, "PKCS", "", b"context".hex()) is None
