"""Mutation batch 691 (docs/quality/mutation/batch-691.md): a kept Teams message whose row has any one
field of the wrong shape is not sent, not only a row where every field is wrong; a row with no wait time
or a created time of 0 is still sent."""

from __future__ import annotations

import json

import pytest

from fabric_desktop.workloads import notify

# id, created, title, raw lines, attempts, error, route, not_before
GOOD = (1, 1_700_000_000.0, "Incident", json.dumps(["line one", "line two"]), 0, "", "default", None)


def _with(**changes):
    names = ("id", "created", "title", "raw", "attempts", "error", "route", "not_before")
    row = dict(zip(names, GOOD, strict=True))
    row.update(changes)
    return tuple(row[n] for n in names)


def test_a_well_formed_row_gives_its_lines():
    assert notify._row_lines(GOOD) == ["line one", "line two"]


@pytest.mark.parametrize("changes", [
    {"created": float("nan")},
    {"created": "yesterday"},
    {"created": -1.0},
    {"created": 32503680000.0},
    {"attempts": float("inf")},
    {"not_before": float("nan")},
    {"title": 5},
    {"title": None},
    {"raw": b'["line one"]'},
    {"route": 7},
], ids=lambda c: next(iter(c)) + "=" + repr(next(iter(c.values()))))
def test_one_bad_field_is_enough_to_refuse_the_row(changes):
    # every other field is fine, so the row's lines would read back if that one field were not checked
    assert notify._row_lines(_with(**changes)) is None


def test_a_row_with_no_route_or_wait_is_still_sent():
    # a NULL not_before (a row kept by hand or by another build, with no wait) is read as 0, not refused
    assert notify._row_lines(_with(route=None, not_before=None)) == ["line one", "line two"]


def test_a_created_time_of_zero_is_still_a_time():
    assert notify._row_lines(_with(created=0.0)) == ["line one", "line two"]
    assert notify._row_lines(_with(created=0)) == ["line one", "line two"]
