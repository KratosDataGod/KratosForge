"""WR-330: aes_encrypt, aes_decrypt and try_aes_decrypt on this PC (spark_aes.py), as Spark 3.5 and Databricks
SQL run them. The fixed values are Spark's own documented examples (the aes_encrypt and aes_decrypt pages of the
Spark 3.5 SQL function reference); the random-IV forms are checked by their length and by round trips."""

from __future__ import annotations

import builtins
import os

import duckdb
import pytest

from fabric_desktop import databricks_coverage, spark_aes, spark_hash, sql


def one(query: str, dialect: str = "spark") -> object:
    if dialect == "databricks":  # a Databricks SQL cell, read as engines.local_sql reads it
        return databricks_coverage.run(query, databricks_coverage.connect())[0][0]
    table = sql.run(query)
    return table.column(0).to_pylist()[0]


# Spark's documented examples: (query, base64 or hex of the result)
DOCUMENTED = [
    ("SELECT base64(aes_encrypt('Spark SQL', '1234567890abcdef', 'ECB', 'PKCS'))", "3lmwu+Mw0H3fi5NDvcu9lg=="),
    (("SELECT base64(aes_encrypt('Spark', 'abcdefghijklmnop12345678ABCDEFGH', 'GCM', 'DEFAULT', "
     "unhex('000000000000000000000000'), 'This is an AAD mixed into the input'))"),
     "AAAAAAAAAAAAAAAAQiYi+sTLm7KD9UcZ2nlRdYDe/PX4"),
    (("SELECT base64(aes_encrypt('Spark', 'abcdefghijklmnop12345678ABCDEFGH', 'CBC', 'DEFAULT', "
     "unhex('00000000000000000000000000000000')))"), "AAAAAAAAAAAAAAAAAAAAAPSd4mWyMZ5mhvjiAPQJnfg="),
    ("SELECT CAST(aes_decrypt(unbase64('3lmwu+Mw0H3fi5NDvcu9lg=='), '1234567890abcdef', 'ECB', 'PKCS') AS STRING)",
     "Spark SQL"),
    (("SELECT CAST(aes_decrypt(unbase64('AAAAAAAAAAAAAAAAQiYi+sTLm7KD9UcZ2nlRdYDe/PX4'), "
     "'abcdefghijklmnop12345678ABCDEFGH', 'GCM', 'DEFAULT', 'This is an AAD mixed into the input') AS STRING)"),
     "Spark"),
    (("SELECT CAST(aes_decrypt(unhex('83F16B2AA704794132802D248E6BFD4E380078182D1544813898AC97E709B28A94'), "
     "'0000111122223333') AS STRING)"), "Spark"),
    (("SELECT CAST(try_aes_decrypt(unhex('6E7CA17BBB468D3084B5744BCA729FB7B2B7BCB8E4472847D02670489D95FA97DBBA7D3210'), "
     "'0000111122223333', 'GCM') AS STRING)"), "Spark SQL"),
]


@pytest.mark.parametrize("dialect", ["spark", "databricks"])
@pytest.mark.parametrize(("query", "want"), DOCUMENTED, ids=range(len(DOCUMENTED)))
def test_spark_documented_examples_give_spark_values(query, want, dialect):
    assert one(query, dialect) == want


@pytest.mark.parametrize(("mode", "length"), [("GCM", 12 + 9 + 16), ("CBC", 16 + 16), ("ECB", 16)])
def test_a_random_iv_is_drawn_and_the_value_comes_back(mode, length):
    query = (f"SELECT octet_length(aes_encrypt('Spark SQL', '0000111122223333', '{mode}')) n, "
             f"CAST(aes_decrypt(aes_encrypt('Spark SQL', '0000111122223333', '{mode}'), '0000111122223333', "
             f"'{mode}') AS STRING) back")
    table = sql.run(query)
    assert table.column(0).to_pylist() == [length]
    assert table.column(1).to_pylist() == ["Spark SQL"]


def test_each_row_draws_its_own_iv():
    """side_effects: DuckDB calls __kf_aes for each row, so the same value gives other bytes each time."""
    table = sql.run("SELECT hex(aes_encrypt('same', '0000111122223333')) FROM range(3)")
    assert len(set(table.column(0).to_pylist())) == 3


def test_binary_and_text_go_in_as_their_bytes():
    assert one("SELECT hex(aes_decrypt(aes_encrypt(unhex('00FF10'), '0000111122223333', 'ECB'), "
               "'0000111122223333', 'ECB'))") == "00FF10"
    assert one("SELECT CAST(aes_decrypt(aes_encrypt('é€😀', unhex('30303030313131313232323233333333'), 'CBC'), "
               "'0000111122223333', 'CBC') AS STRING)") == "é€😀"


def test_null_in_any_argument_gives_null():
    table = sql.run("SELECT aes_encrypt(NULL, '0000111122223333', 'ECB') a, aes_encrypt('Spark', NULL, 'ECB') b, "
                    "aes_decrypt(NULL, '0000111122223333') c, try_aes_decrypt(unhex('00'), NULL) d")
    assert table.to_pylist() == [{"a": None, "b": None, "c": None, "d": None}]


@pytest.mark.parametrize(("query", "says"), [
    ("SELECT aes_encrypt('Spark', 'short', 'ECB')", "AES_KEY_LENGTH"),
    ("SELECT aes_encrypt('Spark', '0000111122223333', 'ECB', 'NONE')", "AES_MODE"),
    ("SELECT aes_encrypt('Spark', '0000111122223333', 'XTS')", "AES_MODE"),
    ("SELECT aes_encrypt('Spark', '0000111122223333', 'ECB', 'PKCS', unhex('00'))", "AES_IV"),
    ("SELECT aes_encrypt('Spark', '0000111122223333', 'CBC', 'PKCS', unhex('00'))", "AES_IV"),
    (("SELECT aes_encrypt('Spark', '0000111122223333', 'CBC', 'PKCS', unhex('00000000000000000000000000000000'), "
     "'aad')"), "AES_MODE_AAD"),
    ("SELECT aes_decrypt(unhex('00112233'), '0000111122223333')", "AES_CRYPTO_ERROR"),
    ("SELECT aes_decrypt(aes_encrypt('Spark', '0000111122223333'), '1111111111111111')", "AES_CRYPTO_ERROR"),
    ("SELECT aes_decrypt(aes_encrypt('Spark', '0000111122223333', 'ECB'), '0000111122223333', 'CBC')",
     "AES_CRYPTO_ERROR"),
    ("SELECT aes_encrypt(42, '0000111122223333', 'ECB')", "takes text or binary"),
])
def test_what_spark_stops_on_stops_here_with_its_error_class(query, says):
    with pytest.raises(Exception, match=says) as caught:
        sql.run(query)
    assert "0000111122223333" not in str(caught.value) and "Spark'" not in str(caught.value)


@pytest.mark.parametrize("query", [
    "SELECT try_aes_decrypt(unhex('00112233'), '0000111122223333')",
    "SELECT try_aes_decrypt(aes_encrypt('Spark', '0000111122223333'), '1111111111111111')",
    "SELECT try_aes_decrypt(aes_encrypt('Spark', '0000111122223333'), 'short')",
    "SELECT try_aes_decrypt(unhex('00'), '0000111122223333', 'XTS')",
])
def test_try_aes_decrypt_gives_null_where_aes_decrypt_stops(query):
    assert one(query) is None


def test_try_aes_encrypt_is_refused_by_name():
    with pytest.raises(Exception, match="try_aes_encrypt.*isn't a Spark 3.5 function"):
        sql.run("SELECT try_aes_encrypt('Spark', '0000111122223333')")


def test_the_module_round_trips_every_key_length_and_mode():
    for size in (16, 24, 32):
        key = os.urandom(size)
        for mode in ("ECB", "CBC", "GCM"):
            for data in (b"", b"x", b"0123456789abcdef", os.urandom(100)):
                aad = b"extra" if mode == "GCM" else b""
                assert spark_aes.decrypt(spark_aes.encrypt(data, key, mode, aad=aad), key, mode, aad=aad) == data


def test_gcm_with_other_aad_doesnt_decrypt():
    key = b"k" * 16
    sealed = spark_aes.encrypt(b"Spark", key, aad=b"one")
    with pytest.raises(spark_aes.AesError, match="AES_CRYPTO_ERROR"):
        spark_aes.decrypt(sealed, key, aad=b"two")


@pytest.mark.parametrize("data", [b"", b"\x00" * 27, b"\x00" * 16, b"\x00" * 33])
def test_short_or_ragged_bytes_stop_without_a_traceback_of_their_own(data):
    for mode in ("GCM", "CBC", "ECB"):
        with pytest.raises(spark_aes.AesError, match="AES_CRYPTO_ERROR"):
            spark_aes.decrypt(data, b"k" * 16, mode)


def test_no_key_or_value_reaches_an_error_message():
    key, data = b"SECRETKEY0123456", b"SECRETVALUE"
    for call in (lambda: spark_aes.decrypt(data, key, "ECB"), lambda: spark_aes.encrypt(data, key[:5]),
                 lambda: spark_aes.encrypt(data, key, "CBC", iv=b"SECRETIV")):
        with pytest.raises(spark_aes.AesError) as caught:
            call()
        assert "SECRET" not in str(caught.value) and "SECRET" not in repr(caught.value.__cause__)


def test_without_cryptography_the_other_functions_still_register(monkeypatch):
    """kf_learner has no cryptography (and so no spark_aes): spark_hash.register leaves __kf_aes out."""
    real = builtins.__import__

    def refuse(name, globals=None, locals=None, fromlist=(), level=0):
        if fromlist and "spark_aes" in fromlist:
            raise ImportError("no AES here")
        return real(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", refuse)
    con = duckdb.connect()
    spark_hash.register(con)
    names = {row[0] for row in con.execute("SELECT function_name FROM duckdb_functions()").fetchall()}
    assert "__kf_aes" not in names and any(n.startswith("__kf_") for n in names)


def test_a_long_mode_or_padding_is_cut_in_the_error():
    """Security QC: both can be column values, so the AES_MODE error repeats at most 20 characters of each."""
    with pytest.raises(spark_aes.AesError) as caught:
        spark_aes.encrypt(b"x", b"k" * 16, "M" * 5000, "P" * 5000)
    message = str(caught.value)
    assert "AES_MODE" in message and "M" * 21 not in message and "P" * 21 not in message and len(message) < 200
