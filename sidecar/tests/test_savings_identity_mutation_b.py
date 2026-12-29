"""More D3 identity tests (savings/identity.py), from a mutation run (docs/quality/mutation/batch-727.md): the
token size limit at its edge, the payload checked and padded by its own length, how deep a value is walked
before it is refused, and a pair with one wrong key. No token is fetched; the tokens are made here."""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest

from fabric_desktop.savings import identity as idn

TID = "72f988bf-86f1-41af-91ab-2d7cd011db47"
OID = "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"
PAIR = {"tid": TID, "oid": OID}


def _seg(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _payload(pad: str = "") -> str:
    return _seg(json.dumps({"tid": TID, "oid": OID, "x": pad}).encode())


def test_a_token_of_exactly_64_kib_is_read_and_one_character_more_isnt():
    head = _seg(b'{"alg":"RS256"}') + "." + _payload() + "."
    exact = head + "s" * (64 * 1024 - len(head))
    assert len(exact) == 65536 and idn.from_token(exact) == PAIR
    assert idn.from_token(exact + "s") is None


def _payload_with_length(mod: int) -> str:
    for n in range(8):
        seg = _payload("p" * n)
        if len(seg) % 4 == mod:
            return seg
    raise AssertionError("no payload of that length")


def test_the_payload_is_padded_by_its_own_length_not_the_headers():
    header = _seg(b'{"alg":"RS256","typ":"JWT"}')  # 36 characters: needs no padding
    assert len(header) % 4 == 0
    for mod in (2, 3):
        assert idn.from_token(f"{header}.{_payload_with_length(mod)}.sig") == PAIR, mod


def test_the_payload_itself_must_be_unpadded_base64url():
    header = _seg(b'{"alg":"RS256","typ":"JWT"}')
    seg = _payload_with_length(2)
    padded = seg + "=="
    assert json.loads(base64.urlsafe_b64decode(padded))["oid"] == OID  # it would decode
    assert idn.from_token(f"{header}.{padded}.sig") is None
    assert idn.from_token(f"not base64 at all.{seg}.sig") == PAIR, "only the payload is read"


def _lists(levels: int, inner: Any = "plain") -> Any:
    value = inner
    for _ in range(levels):
        value = [value]
    return value


def test_a_value_eight_levels_down_is_read_and_nine_is_too_deep():
    assert idn._looks_like_person(_lists(8)) is False
    assert idn._looks_like_person(_lists(9)) is True
    assert idn._looks_like_person(_lists(8, "ann@contoso.com")) is True


def test_mapping_keys_and_values_each_count_one_level():
    # a mapping seven levels down: its key's insides, or its value's, are the ninth level
    assert idn._looks_like_person(_lists(7, {("plain",): 1})) is True
    assert idn._looks_like_person(_lists(7, {"plain": ["plain"]})) is True
    assert idn._looks_like_person(_lists(6, {("plain",): 1})) is False
    assert idn._looks_like_person(_lists(6, {"plain": ["plain"]})) is False


def test_a_pair_with_another_key_in_place_of_oid_is_refused_by_name():
    with pytest.raises(ValueError, match="exactly tid and oid"):
        idn.check({"tid": TID, "name": OID})
