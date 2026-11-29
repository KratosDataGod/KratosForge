"""Mutation-testing kills for savings/attribution.py (docs/quality/mutation-testing.md, batch 596): a
figure exactly at the baseline is shown as it is, not floored below it."""

from __future__ import annotations

import math

from fabric_desktop import measurement as ms
from fabric_desktop.savings import attribution as at

# 0.000249 is on the 6-place grid, but 0.000249 * 1e6 is a hair below 249, so flooring it gives 0.000248.
AT_GRID = 0.000249


def cu(value):
    return {"value": value, "unit": ms.CU_HOURS, "classification": ms.MEASURED}


def test_the_example_value_floors_below_itself():
    assert round(AT_GRID, 6) == AT_GRID
    assert math.floor(AT_GRID * 1e6) / 1e6 < AT_GRID


def test_a_figure_equal_to_the_baseline_is_shown_as_it_is():
    assert at._shown(AT_GRID, AT_GRID) == AT_GRID
    assert at._shown(AT_GRID, None) == AT_GRID


def test_a_figure_just_over_the_baseline_is_capped_under_it():
    assert at._shown(0.0000025, 0.000002) <= 0.000002


def test_a_whole_baseline_saved_is_shown_as_the_baseline():
    run = {"execution_id": "e1", "workload_key": "nb:sales", "baseline_version": "b1",
           "at": "2026-11-10T00:00:00Z", "ran": at.PC}
    opt = {"optimization_id": "o1", "implemented_at": "2026-11-05T00:00:00Z", "action": "optimize_in_place",
           "state": "verified", "after": cu(0.0)}
    out = at.attribute(run, cu(AT_GRID), [opt], overhead=cu(0.0))
    assert out["gross_cu_hours"] == AT_GRID
    assert out["net_cu_hours"] == AT_GRID
