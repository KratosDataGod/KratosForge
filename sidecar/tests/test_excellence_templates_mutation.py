"""Kill tests for excellence/templates.py (mutation testing batch 636).

Each test pins a length limit, a count in a caveat, the JSON's exact form or the never-raise guard the
module's other tests left open."""

from __future__ import annotations

import json
from typing import Any

from fabric_desktop.excellence import templates as tp

LEFT_OUT = "{n} {what} left out, because their names can't be written safely here. Change those by hand."
LISTS = "The finding lists {n} of {total} {what}. Change the others the same way."


def fail(control_id: str, **detail: Any) -> list[dict[str, Any]]:
    return tp.for_outcome({"control_id": control_id, "outcome": "fail", "detail": detail})


def own_caveats(proposal: dict[str, Any], fixed: int) -> list[str]:
    """The caveats after the preview line and the template's ``fixed`` ones: the counted ones."""
    return proposal["caveats"][1 + fixed:]


def test_a_name_of_255_characters_is_safe_and_one_of_256_may_be_cut_short():
    assert tp.json_string("a" * 255) == json.dumps("a" * 255)
    assert tp.json_string("a" * 256) is None
    assert tp.tmdl_name("a" * 256) is None


def test_json_names_keep_their_own_letters():
    assert tp.json_string("Sales é 名前") == '"Sales é 名前"'


def test_the_activation_patch_is_indented_by_two_and_keeps_its_letters():
    [proposal] = fail("FEA-REL-003", inactive=["Copy é"], count=1)
    assert proposal["text"] == '[\n  {\n    "name": "Copy é",\n    "state": "Active"\n  }\n]\n'


def test_the_workspace_patch_is_indented_by_two_and_keeps_its_letters():
    [proposal] = fail("FEA-DEVOPS-002", activities=["Nb é"], count=1)
    assert proposal["text"] == json.dumps(
        {"parameters": {"target_workspace_id": {"type": "string", "defaultValue": "<workspace id>"}},
         "activities": [{"name": "Nb é", "typeProperties": {"workspaceId": {
             "value": "@pipeline().parameters.target_workspace_id", "type": "Expression"}}}]},
        ensure_ascii=False, indent=2) + "\n"


def test_an_activity_name_that_cant_be_written_is_counted_as_left_out():
    [proposal] = fail("FEA-REL-003", inactive=["Copy", "a\nb"], count=2)
    assert own_caveats(proposal, 3) == [LEFT_OUT.format(n=1, what="activities")]


def test_a_relationship_one_end_of_which_cant_be_read_is_left_out_and_the_rest_kept():
    [proposal] = fail("FEA-SM-001", relationships=["A.a to B.b", "A.a.x to B.b"], count=2)
    assert proposal["text"].count("relationship <relationship id>") == 1
    assert own_caveats(proposal, 2) == [LEFT_OUT.format(n=1, what="relationships")]


def test_visible_keys_count_what_was_shown_and_left_out():
    [proposal] = fail("FEA-SM-006", objects=["F.k1", "F.k2", "bad\n.x"], count=5)
    assert own_caveats(proposal, 2) == [LEFT_OUT.format(n=1, what="columns"),
                                        LISTS.format(n=3, total=5, what="columns")]
    [proposal] = fail("FEA-SM-006", objects=["F.k1", "F.k2"], count=3)
    assert own_caveats(proposal, 2) == [LISTS.format(n=2, total=3, what="columns")]


def test_a_finding_that_lists_all_it_counted_says_nothing_more():
    [proposal] = fail("FEA-SM-006", objects=["F.k1", "bad\n.x"], count=2)
    assert own_caveats(proposal, 2) == [LEFT_OUT.format(n=1, what="columns")]
    [proposal] = fail("FEA-SM-006", objects=["F.k1", "F.k2"], count=2)
    assert own_caveats(proposal, 2) == []


def test_a_template_that_fails_on_odd_detail_gives_no_proposals(monkeypatch):
    def odd(o: dict[str, Any]) -> list[dict[str, Any]]:
        raise TypeError("odd detail")

    monkeypatch.setitem(tp._BUILDERS, "FEA-SM-001", odd)
    assert fail("FEA-SM-001", relationships=["A.a to B.b"]) == []
