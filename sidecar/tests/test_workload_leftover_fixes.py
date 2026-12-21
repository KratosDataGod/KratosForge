"""A run log duration of true or false, and the message for malformed saved notification routes."""

from __future__ import annotations

import pytest

from fabric_desktop.workloads import inventory as inv
from fabric_desktop.workloads.platform_notify import PlatformRouting


@pytest.mark.parametrize("seconds", [True, False])
def test_a_run_whose_duration_is_true_or_false_has_no_end(seconds):
    r = inv.meta_run({"run_id": "r1", "started_at": "2026-11-18T10:00:00Z", "seconds": seconds}, "prod", "s")
    assert r["id"] == "r1" and r["started_at"] == "2026-11-18T10:00:00+00:00" and r["ended_at"] is None


@pytest.mark.parametrize("raw", [{"routes": "abc"}, {"routes": [None]}, None])
def test_malformed_saved_routes_say_how_to_fix_them(raw):
    with pytest.raises(ValueError, match="^The saved notification routes aren't a list of routes. Set the routes again, then save.$"):
        PlatformRouting.parse(raw, saved=True)


@pytest.mark.parametrize("raw", [{"routes": "abc"}, {"routes": [None]}, None])
def test_malformed_routes_being_saved_name_the_field(raw):
    with pytest.raises(ValueError, match="^routes is a list of routes$"):
        PlatformRouting.parse(raw)
