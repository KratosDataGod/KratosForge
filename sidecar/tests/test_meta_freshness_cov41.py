"""meta/freshness.py (cov41): a [freshness] table that promises nothing, and a promise of a time of day only."""

from __future__ import annotations

from fabric_desktop.meta import freshness

ENVS = ("dev", "test", "prod")


def test_a_freshness_table_with_only_envs_says_what_it_needs():
    assert freshness.problems("orders", {"freshness": {"envs": ["dev"]}}, ENVS) == [
        "orders: [freshness] needs within_hours, by, or both"]
    assert freshness.promise({"freshness": {"envs": ["dev"]}}) is None


def test_a_promise_of_a_time_only_writes_no_hours():
    text = freshness.set_promise('name = "orders"\n', None, "07:30", ["prod"])
    assert text == 'name = "orders"\n\n[freshness]\nby = "07:30"\nenvs = ["prod"]\n'
    assert "within_hours" not in text
