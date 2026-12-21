"""Evidence records (excellence/evidence.py): the guards against records that can't be read.

A subject id over the length limit is refused; a stored payload that can't be hashed (a cycle, or
nesting deeper than Python can walk) is a problem, not a crash; a shape check that recurses too
deep is "doesn't fit"; and a record whose other fields can't be written out is set aside by the
Bundle instead of breaking it."""

from __future__ import annotations

import pytest

from fabric_desktop.excellence import evidence as ev

AT = "2026-11-20T09:00:00+00:00"


def rec(kind="workspace.info", payload=None, sid="w1"):
    return ev.record(kind, ev.subject("workspace", sid), source="GET x", confidence="measured", collected_at=AT,
                     payload={"n": 1} if payload is None else payload)


def deep(levels):
    v: list = []
    for _ in range(levels):
        v = [v]
    return v


def test_a_subject_id_at_the_limit_is_kept_and_one_over_is_refused():
    at = "w" * ev.MAX_NAME
    assert ev.subject("workspace", at)["id"] == at
    with pytest.raises(ValueError, match=f"a subject id is at most {ev.MAX_NAME} characters"):
        ev.subject("workspace", at + "w")
    with pytest.raises(ValueError, match="at most"):
        ev.record("workspace.info", {"type": "workspace", "id": at + "w"}, source="s", confidence="measured",
                  collected_at=AT, payload=1)


def test_a_stored_payload_with_a_cycle_is_a_problem_not_a_crash():
    r = rec()
    loop: dict = {}
    loop["self"] = loop
    r["payload"] = loop
    assert ev.problems(r) == ["payload can't be read"]


def test_a_stored_payload_nested_deeper_than_python_can_walk_is_a_problem():
    r = rec()
    r["payload"] = deep(100_000)
    assert ev.problems(r) == ["payload can't be read"]


def test_the_bundle_sets_an_unreadable_payload_aside():
    good, bad = rec(sid="w1"), rec(sid="w2")
    loop: list = []
    loop.append(loop)
    bad["payload"] = loop
    b = ev.Bundle([good, bad])
    assert [r["id"] for r in b.records] == [good["id"]]
    assert b.rejected == [{"id": bad["id"], "problems": ["payload can't be read"]}]


def test_a_shape_that_recurses_past_the_limit_doesnt_fit():
    tree: list = []
    tree.append(tree)  # a list of lists of lists ...: a recursive shape
    assert ev.fits(deep(3), tree) is True
    assert ev.fits(deep(100_000), tree) is False


def test_a_record_whose_subject_cant_be_written_out_is_set_aside_by_the_bundle():
    """problems() reads only the subject's type and id, and the hash covers the payload only, so a
    subject with a cycle in another field passes them; the Bundle still can't sort it, and rejects it."""
    good, bad = rec(sid="w1"), rec(sid="w2")
    bad["subject"]["extra"] = bad["subject"]
    assert ev.problems(bad) == []
    b = ev.Bundle([good, bad])
    assert [r["id"] for r in b.records] == [good["id"]]
    assert b.rejected == [{"id": bad["id"], "problems": ["record can't be read"]}]
    assert b.get("w2", "workspace.info") == []


@pytest.mark.parametrize("subj", [None, "w1", ["workspace", "w1"]])
def test_evidence_without_a_subject_dict_is_refused(subj):
    with pytest.raises(ValueError, match="evidence needs a subject"):
        ev.record("workspace.info", subj, source="s", confidence="measured", collected_at=AT, payload=1)


def test_a_required_key_missing_from_a_payload_doesnt_fit_but_an_optional_one_may_be_absent():
    spec = {"users": [str], "?guests": [str]}
    assert ev.fits({"users": ["a"]}, spec) is True
    assert ev.fits({"guests": ["a"]}, spec) is False
    assert ev.fits({"users": ["a"], "guests": [1]}, spec) is False
