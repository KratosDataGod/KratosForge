"""Mutation batch 604: excellence/profiles.py, weights that aren't finite numbers, severity weights that
leave a severity out, and how an unknown profile's id is cut in the message
(docs/quality/mutation/batch-604.md)."""

from __future__ import annotations

import dataclasses

import pytest

from fabric_desktop.excellence import profiles as pf


def test_a_nan_weight_is_refused_even_though_the_sum_check_cant_see_it():
    base = pf.get()
    weights = dict(base.weights, architecture=float("nan"))
    assert pf.problems(dataclasses.replace(base, weights=weights)) == ["weights are numbers of 0 or more"]


def test_a_flag_or_text_weight_is_not_a_number():
    assert pf._number(True) is False
    assert pf._number("5") is False
    assert pf._number(float("inf")) is False
    assert pf._number(2.5) is True


def test_severity_weights_that_leave_a_severity_out_are_refused():
    base = pf.get()
    weights = {k: v for k, v in base.severity_weights.items() if k != "informational"}
    assert pf.problems(dataclasses.replace(base, severity_weights=weights)) == [
        "severity weights name every severity, each 0 or more"]


def test_an_unknown_profile_id_is_cut_to_64_characters():
    with pytest.raises(ValueError) as caught:
        pf.get("p" * 100)
    assert str(caught.value) == f"unknown profile {'p' * 63 + '…'!r}"


@pytest.mark.parametrize("bad", [-1, float("nan")])
def test_a_negative_or_nan_severity_weight_is_refused(bad):
    base = pf.get()
    weights = dict(base.severity_weights, low=bad)
    assert pf.problems(dataclasses.replace(base, severity_weights=weights)) == [
        "severity weights name every severity, each 0 or more"]
