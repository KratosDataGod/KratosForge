"""Mutation batch 573: excellence/evidence.py, re-scored with --kinds all. Text cut at its limits, the one text of
a mapping with mixed keys, what may be a resource id, the length of a subject id, how a stored record's problems
are worded, and the payload shapes: a finite number, a map of text keys, and False (never None) when a payload
doesn't fit."""

from __future__ import annotations

import pytest

from fabric_desktop.excellence import evidence as ev


def test_text_keeps_exactly_its_limit_and_cuts_one_more():
    assert ev.MAX_TEXT == 2000
    assert ev.text("a" * 256) == "a" * 256
    assert ev.text("a" * 257) == "a" * 255 + "…"
    assert ev.text("b" * 2000, ev.MAX_TEXT) == "b" * 2000


@pytest.mark.parametrize("key, written", [(None, "null"), (True, "true"), (1, "1"), (1.5, "1.5"), ((1, 2), "(1, 2)")])
def test_a_key_that_isnt_text_is_written_as_json_writes_it_or_as_text(key, written):
    assert ev._json_key(key) == written


def test_mixed_keys_are_sorted_by_their_json_text_then_their_type():
    assert ev.canonical({1: "a", "b": 2, None: 3}) == '{"1":"a","b":2,"null":3}'
    assert ev.canonical({1: "x", "1": "y"}) == '{"1":"x","1":"y"}'  # int sorts before str on a tie
    assert ev.canonical({"1": "y", 1: "x"}) == '{"1":"x","1":"y"}'


def test_mixed_keys_keep_non_ascii_text_as_it_is():
    assert ev.canonical({"é": "ü", 2: ["ß"]}) == '{"2":["ß"],"é":"ü"}'


@pytest.mark.parametrize("value, ok", [
    ("a", True), (7, True), ("a" * 256, True),
    ("", False), ("a" * 257, False), (True, False), (1.5, False), (None, False),
])
def test_a_resource_id_is_text_or_a_number_of_1_to_256_characters(value, ok):
    assert ev.ok_id(value) is ok


def test_a_subject_id_of_exactly_256_characters_is_kept():
    assert ev.subject("workspace", "w" * 256)["id"] == "w" * 256
    with pytest.raises(ValueError, match="at most 256 characters"):
        ev.subject("workspace", "w" * 257)


def _rec(**change):
    rec = ev.record("k", ev.subject("workspace", "ws1"), source="s", confidence="measured",
                    collected_at="2026-11-28T00:00:00Z", payload={"n": 1})
    return rec | change


def test_an_unknown_schema_or_confidence_is_named_by_its_first_64_characters():
    out = ev.problems(_rec(schema="x" * 100, confidence="y" * 100))
    assert out == [f"unknown schema {'x' * 63 + '…'!r}", f"unknown confidence {'y' * 63 + '…'!r}"]


@pytest.mark.parametrize("subj", [{"type": "nope", "id": "ws1"}, {"type": "workspace", "id": 5},
                                  {"type": "workspace", "id": ""}, "ws1"])
def test_a_stored_subject_needs_a_known_type_and_a_text_id(subj):
    assert ev.problems(_rec(subject=subj)) == ["subject isn't a workspace, capacity or item with an id"]


def test_a_payload_of_the_wrong_shape_is_named_by_its_kinds_first_64_characters():
    kind = "q" * 100
    rec = ev.record(kind, ev.subject("workspace", "ws1"), source="s", confidence="measured",
                    collected_at="2026-11-28T00:00:00Z", payload={"n": "one"})
    bundle = ev.Bundle([rec], {kind: {"n": float}})
    assert bundle.rejected == [{"id": rec["id"], "problems": [f"payload isn't shaped as {'q' * 63 + '…'} evidence"]}]


@pytest.mark.parametrize("value, ok", [(1, True), (1.5, True), (True, False), (float("nan"), False),
                                       (float("inf"), False), ("1", False)])
def test_a_number_shape_is_a_finite_int_or_float_never_a_flag(value, ok):
    assert ev.fits(value, float) is ok


@pytest.mark.parametrize("value, ok", [({"a": 1}, True), ({"a": "x"}, False), ({1: 1}, False), ([1], False)])
def test_a_map_has_text_keys_and_values_of_its_shape(value, ok):
    assert ev.fits(value, ev.Map(float)) is ok


@pytest.mark.parametrize("value, spec", [("x", {"a": float}), ({}, {"a": float}), ({"a": "x"}, {"a": float})])
def test_a_payload_that_doesnt_fit_is_false_not_none(value, spec):
    assert ev.fits(value, spec) is False


def test_a_shape_check_that_recurses_too_deep_doesnt_fit():
    def deep(v):
        raise RecursionError

    assert ev.fits({"a": 1}, deep) is False
