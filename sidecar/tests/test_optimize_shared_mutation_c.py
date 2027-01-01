"""Mutation batch 804 (docs/quality/mutation/batch-804.md): a recommendation state a newer version wrote is
named in the refusal cut to 40 characters, the last one an ellipsis (#3715)."""
from __future__ import annotations

import pytest

from fabric_desktop.optimize.shared import Shared


def test_a_newer_state_is_shown_cut_to_40_characters():
    shared = Shared.__new__(Shared)
    shared._check_writable = lambda: None
    shared.recommendations = lambda *a, **k: [{"recommendation_id": "r1", "state": "y" * 60}]
    with pytest.raises(ValueError) as refused:
        shared.set_recommendation_state("r1", "open")
    assert str(refused.value) == ("A newer version of KratosForge marked this recommendation " + "y" * 39
                                  + "…. Update KratosForge to change it here.")
