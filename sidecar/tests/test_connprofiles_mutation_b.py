"""Mutation batch 597 (docs/quality/mutation/batch-597.md): connprofiles.py's nesting limit is exactly 32 levels,
counted from the top of the profile, and a few levels deep is fine."""

from __future__ import annotations

import pytest

from fabric_desktop import connprofiles as cp

TOO_DEEP = "The profile is nested more than 32 levels deep, so it isn't a connection profile."


def _nested(levels: int) -> list:
    value: list = []
    for _ in range(levels - 1):
        value = [value]
    return value


def test_the_limit_is_32_levels():
    assert cp.MAX_DEPTH == 32
    assert cp._too_deep(_nested(32)) is False  # the innermost list is at level 31
    assert cp._too_deep([_nested(32)]) is False  # level 32
    assert cp._too_deep([[_nested(32)]]) is True  # level 33
    assert cp._too_deep({"a": {"b": [1, {"c": 2}]}}) is False


def test_a_profile_one_level_past_the_limit_is_refused():
    deep = {"name": "P", "kind": "local", "runtime": {"packages": _nested(32)}}  # packages' innermost: level 33
    assert cp.problems(deep) == [TOO_DEEP]
    with pytest.raises(cp.ProfileError, match="nested more than 32 levels"):
        cp.import_({"kind": "kratosforge.connection-profile", "profile": deep})
    ok = {"name": "P", "kind": "local", "runtime": {"packages": _nested(31)}}
    assert TOO_DEEP not in cp.problems(ok)


def test_an_import_gets_a_new_id_not_in_use():
    p = cp.import_({"kind": "kratosforge.connection-profile", "profile": {"name": "P", "kind": "local"}},
                   existing_ids={"p-000000000000"})
    assert p["id"].startswith("p-") and len(p["id"]) == 14 and p["id"] != "p-000000000000"
