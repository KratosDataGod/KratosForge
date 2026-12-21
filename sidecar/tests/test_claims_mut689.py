"""Mutation batch 689: claims.py. Claims of exactly MAX_CLAIMS (4096) characters are taken and one more
is refused, and a challenge sent without its base64 padding is padded to a multiple of four."""

from __future__ import annotations

import base64

from fabric_desktop import claims


def _header(text: str) -> dict:
    raw = base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")
    return {"WWW-Authenticate": f'Bearer error="insufficient_claims", claims="{raw}"'}


def test_claims_of_exactly_4096_characters_are_taken_and_4097_refused():
    assert claims.MAX_CLAIMS == 4096
    at_limit = '{"a":"' + "x" * 4088 + '"}'
    assert len(at_limit) == 4096
    assert claims.challenge(_header(at_limit)) == at_limit
    over = '{"a":"' + "x" * 4089 + '"}'
    assert claims.challenge(_header(over)) == ""


def test_unpadded_base64_is_padded_to_a_multiple_of_four():
    # 7 bytes are 10 base64 characters, which need two "=" to decode
    text = '{"a":1}'
    assert len(base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")) == 10
    assert claims.challenge(_header(text)) == text
