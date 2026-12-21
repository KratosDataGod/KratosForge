"""Kill tests for savings/records.py (mutation testing batch 629).

Each test pins a refusal, a limit or a returned value the module's other tests left open."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

import pytest

from fabric_desktop.savings import records as rd
from tests.test_savings_records import (
    PC_A, PC_B, ROLLBACK, _verified, at, change, measured, estimated, proposal, run, start, step, walk,
)


def _nested(levels: int) -> Any:
    value: Any = "x"
    for _ in range(levels):
        value = {"a": value}
    return value


def test_input_nests_up_to_eight_levels_and_no_further():
    assert rd.MAX_DEPTH == 8
    p = proposal()
    p["extra"] = _nested(7)  # the proposal is level 0, so the innermost value is at level 8
    rd.create(p, installation_id=PC_A)
    p = proposal()
    p["extra"] = _nested(8)
    with pytest.raises(ValueError, match="nests more than 8 levels deep"):
        rd.create(p, installation_id=PC_A)


def test_a_list_at_the_top_nests_from_level_zero():
    rows = walk(rd.ACCEPTED, rd.APPLIED, rd.VALIDATING, rd.VERIFIED)
    with pytest.raises(ValueError, match="nests more than 8 levels deep"):
        rd.reverse(rows, based_on_version=5, at="2026-11-20T00:00:00Z", reason="x", installation_id=PC_A,
                   ledger_events=[_nested(8)])


def test_a_reason_that_isnt_text_is_refused():
    rows = start()
    with pytest.raises(ValueError, match="The reason must be text, not int."):
        rd.transition(rows, change(rows, rd.ACCEPTED, reason=5))


def test_a_reason_is_needed_only_where_the_state_needs_one():
    rows = start()
    out = rd.transition(rows, change(rows, rd.ACCEPTED, reason=""))
    assert out["record"]["reason"] == ""
    with pytest.raises(ValueError, match="The reason is needed, in plain words."):
        rd.transition(rows, change(rows, rd.DISMISSED, reason="  "))


def test_a_time_that_isnt_text_or_a_datetime_is_refused():
    rows = start()
    with pytest.raises(ValueError, match="must be an ISO 8601 date and time with its time zone, not 5"):
        rd.transition(rows, change(rows, rd.ACCEPTED, at_=5))
    with pytest.raises(ValueError, match="with its time zone"):
        rd.transition(rows, change(rows, rd.ACCEPTED, at_="not a time"))


def test_rollback_information_is_checked_when_applying():
    rows = walk(rd.ACCEPTED)
    with pytest.raises(ValueError, match="Rollback information says how to undo the change"):
        rd.transition(rows, change(rows, rd.APPLIED, rollback="redeploy"))
    with pytest.raises(ValueError, match="Rollback information has extra; it takes method, note, restore_ref, targets."):
        rd.transition(rows, change(rows, rd.APPLIED, rollback=ROLLBACK | {"extra": 1}))
    with pytest.raises(ValueError, match="The rollback method is one of"):
        rd.transition(rows, change(rows, rd.APPLIED, rollback=ROLLBACK | {"method": "pray"}))
    with pytest.raises(ValueError, match="Rollback targets are artifact keys"):
        rd.transition(rows, change(rows, rd.APPLIED, rollback=ROLLBACK | {"targets": "ws-1/nb-1"}))
    with pytest.raises(ValueError, match="Rollback targets are artifact keys"):
        rd.transition(rows, change(rows, rd.APPLIED, rollback=ROLLBACK | {"targets": ["bad name!"]}))


def test_a_rollback_restore_ref_given_is_used_and_checked():
    rows = walk(rd.ACCEPTED)
    out = rd.transition(rows, change(rows, rd.APPLIED, rollback=ROLLBACK | {"restore_ref": "def:sha256:ccc333"}))
    plan = json.loads(out["record"]["rollback"])
    assert plan["restore_ref"] == "def:sha256:ccc333" and plan["restorable"] is True
    assert plan["targets"] == ["ws-1/nb-1"]


def _bad_proposal(**record: Any) -> dict:
    p = proposal()
    p["record"] |= record
    return p


def test_create_refuses_what_isnt_a_links_proposal():
    for bad in (None, [], {"record": None}, {"record": []}):
        with pytest.raises(ValueError, match="A record starts from a proposal of links.from_finding"):
            rd.create(bad, installation_id=PC_A)
    with pytest.raises(ValueError, match="doesn't carry the optimization id its fingerprint gives"):
        rd.create(_bad_proposal(fingerprint=""), installation_id=PC_A)
    with pytest.raises(ValueError, match="must start as version 1, proposed"):
        rd.create(_bad_proposal(version=2), installation_id=PC_A)
    with pytest.raises(ValueError, match="doesn't carry the id links gives it"):
        rd.create(_bad_proposal(record_id="r-0"), installation_id=PC_A)
    with pytest.raises(ValueError, match="has rollback or an optimized reference"):
        rd.create(_bad_proposal(rollback="{}"), installation_id=PC_A)
    with pytest.raises(ValueError, match="has rollback or an optimized reference"):
        rd.create(_bad_proposal(optimized_ref="def:sha256:bbb222"), installation_id=PC_A)
    with pytest.raises(ValueError, match="has extra_column, which a record doesn't hold"):
        rd.create(_bad_proposal(extra_column=1), installation_id=PC_A)
    with pytest.raises(ValueError, match="must be an ISO 8601 date and time"):
        rd.create(_bad_proposal(at="yesterday"), installation_id=PC_A)


def test_history_refuses_what_isnt_a_list_of_rows():
    for bad in (None, [], {}):
        with pytest.raises(ValueError, match="A record's history is a non-empty list of its version rows."):
            rd.history(bad)
    with pytest.raises(ValueError, match="A version row must be a row"):
        rd.history(start() + ["row"])


def test_history_refuses_two_optimizations_and_a_bad_first_state():
    rows = start()
    other = dict(rows[0]) | {"optimization_id": "opt-other", "version": 2}
    with pytest.raises(ValueError, match="A history holds the rows of one optimization."):
        rd.history(rows + [other])
    first = dict(rows[0]) | {"state": rd.ACCEPTED}
    with pytest.raises(ValueError, match="starts as 'accepted', not proposed or open"):
        rd.history([first])


def test_history_refuses_a_later_row_with_the_wrong_id():
    rows = walk(rd.ACCEPTED)
    rows[1] = rows[1] | {"record_id": "r-wrong"}
    with pytest.raises(ValueError, match="Version 2 of optimization .* doesn't carry the id its version gives"):
        rd.history(rows)


def test_a_change_must_be_a_dict_with_known_keys():
    rows = start()
    with pytest.raises(ValueError, match="A change is a dict"):
        rd.transition(rows, [("state", rd.ACCEPTED)])
    with pytest.raises(ValueError, match="A change has extra, which a record doesn't hold"):
        rd.transition(rows, change(rows, rd.ACCEPTED) | {"extra": 1})


def test_an_earlier_unchanged_head_is_only_ever_a_retry_or_a_conflict():
    rows = walk(rd.ACCEPTED)
    # The very change that made version 2, sent again: the stored row, nothing new.
    again = rd.transition(rows, change(rows[:1], rd.ACCEPTED))
    assert again["new"] is False and again["record"] == rows[1]
    # A different change from the same version is a conflict.
    with pytest.raises(rd.VersionConflict):
        rd.transition(rows, change(rows[:1], rd.DISMISSED))


def test_a_retry_of_a_revert_returns_the_rollback_plan():
    rows = walk(rd.ACCEPTED, rd.APPLIED)
    first = change(rows, rd.REVERTED)
    rows = rows + [rd.transition(rows, first)["record"]]
    again = rd.transition(rows, first)
    assert again["new"] is False and again["rollback"]["method"] == "redeploy_definition"
    assert again["times"]["rolled_back_at"] == rows[-1]["at"]


def test_a_new_version_row_is_returned_with_its_fields():
    rows = start()
    out = rd.transition(rows, change(rows, rd.ACCEPTED, device=PC_B))
    rec = out["record"]
    assert rec["version"] == 2 and rec["state"] == rd.ACCEPTED and rec["previous_state"] == rd.PROPOSED
    assert rec["installation_id"] == PC_B and rec["record_id"] == rd.version_record_id(rec["optimization_id"], 2)


def test_reverse_refuses_bad_ledger_events_and_re_attributions():
    rows, _ = _verified()
    base = {"based_on_version": 5, "at": "2026-11-20T00:00:00Z", "reason": "Never deployed",
            "installation_id": PC_A}
    with pytest.raises(ValueError, match="as a list"):
        rd.reverse(rows, ledger_events={"execution_id": "e1"}, **base)
    for bad in (["e1"], [{"layer": "x"}], [{"execution_id": ""}]):
        with pytest.raises(ValueError, match="A ledger event needs its execution_id."):
            rd.reverse(rows, ledger_events=bad, **base)
    for bad in (["e1"], [{"optimizations": []}]):
        with pytest.raises(ValueError, match="A re-attribution is an attribution.attribute result."):
            rd.reverse(rows, ledger_events=[], reattributed=bad, **base)


def test_a_re_attribution_that_credits_it_through_a_layer_is_refused():
    rows, oid = _verified()
    base = {"based_on_version": 5, "at": "2026-11-20T00:00:00Z", "reason": "Never deployed",
            "installation_id": PC_A, "ledger_events": []}
    for layer in ({"optimization_id": oid}, {"optimization_ids": [oid]}):
        with pytest.raises(ValueError, match="still credits"):
            rd.reverse(rows, reattributed=[{"execution_id": "e1", "optimizations": [], "layers": [layer]}], **base)
    out = rd.reverse(rows, reattributed=[{"execution_id": "e1", "optimizations": [],
                                          "layers": [{"optimization_id": "opt-other", "optimization_ids": []}]}],
                     **base)
    assert out["events"] == []


def test_a_layer_order_that_isnt_a_whole_number_counts_as_zero():
    assert rd._layer_order({"layer_order": 3}) == 3
    assert rd._layer_order({"layer_order": True}) == 0
    assert rd._layer_order({"layer_order": "3"}) == 0
    assert rd._layer_order({}) == 0


def test_a_run_whose_other_layers_came_first_is_not_flagged():
    rows, oid = _verified()
    opt = rd.for_attribution(rows, after=measured(6))
    ledger = at.attribute(run(), measured(10), [opt], local_avoided=estimated(9))["layers"]
    for e in ledger:
        if str(e["layer"]) != oid:
            e["layer_order"] = -1
    out = rd.reverse(rows, based_on_version=5, at="2026-11-20T00:00:00Z", reason="Applied to the wrong item",
                     installation_id=PC_A, ledger_events=ledger)
    assert out["needs_reattribution"] == []


def test_accrues_at_the_exact_times():
    rows, _ = _verified()
    applied = rd.times(rows)["implemented_at"]
    assert rd.accrues(rows, applied) is True
    assert rd.accrues(rows, "2026-11-01T00:00:00Z") is False
    reverted = step(rows, rd.REVERTED, at_="2026-11-15T00:00:00Z")
    assert rd.accrues(reverted, rd.times(reverted)["rolled_back_at"]) is False
    assert rd.accrues(reverted, "2026-11-14T23:00:00Z") is True


def test_a_rollback_note_is_optional():
    rows = walk(rd.ACCEPTED)
    note_free = {k: v for k, v in ROLLBACK.items() if k != "note"}
    out = rd.transition(rows, change(rows, rd.APPLIED, rollback=note_free))
    assert json.loads(out["record"]["rollback"])["note"] == ""


def test_the_rollback_is_stored_with_its_keys_sorted():
    rows = walk(rd.ACCEPTED, rd.APPLIED)
    stored = rows[-1]["rollback"]
    assert stored == json.dumps(json.loads(stored), sort_keys=True)
    assert list(json.loads(stored)) == sorted(json.loads(stored))


def test_reverting_a_stored_row_with_no_rollback_is_refused():
    rows = walk(rd.ACCEPTED, rd.APPLIED)
    rows[-1] = rows[-1] | {"rollback": None}
    with pytest.raises(rd.TransitionRefused, match="has no rollback information, so there is nothing recorded"):
        rd.transition(rows, change(rows, rd.REVERTED))


def test_a_datetime_needs_its_time_zone():
    rows = start()
    with pytest.raises(ValueError, match="with its time zone"):
        rd.transition(rows, change(rows, rd.ACCEPTED, at_=dt.datetime(2026, 11, 3, 9, 0)))
    out = rd.transition(rows, change(rows, rd.ACCEPTED, at_=dt.datetime(2026, 11, 3, 9, 0, tzinfo=dt.timezone.utc)))
    assert out["record"]["at"].startswith("2026-11-03T09:00:00")


def test_a_refused_move_lists_where_the_state_can_go():
    rows = start()
    with pytest.raises(rd.TransitionRefused, match="From proposed it can move to accepted, accepted_risk, dismissed, "
                                                   "retired, superseded."):
        rd.transition(rows, change(rows, rd.APPLIED))
    final = walk(rd.SUPERSEDED)
    with pytest.raises(rd.TransitionRefused, match="it can move to nothing: it is final"):
        rd.transition(final, change(final, rd.OPEN))


def test_a_retry_says_what_it_was_based_on_and_writes_nothing():
    rows = walk(rd.ACCEPTED)
    again = rd.transition(rows, change(rows[:1], rd.ACCEPTED))
    assert again["previous"] == rows[0] and again["written"] is False and again["rollback"] is None


def test_an_unsplit_event_of_another_optimization_does_not_stop_this_ones_reversal():
    rows, oid = _verified()
    opt = rd.for_attribution(rows, after=measured(6))
    ledger = at.attribute(run(), measured(10), [opt], local_avoided=estimated(9))["layers"]
    other = next(e for e in ledger if str(e["layer"]) != oid)
    ledger.append(other | {"layer": at.UNATTRIBUTED, "optimization_ids": ["opt-other"],
                           "ledger_event_id": "ev-unsplit-other"})
    out = rd.reverse(rows, based_on_version=5, at="2026-11-20T00:00:00Z", reason="Applied to the wrong item",
                     installation_id=PC_A, ledger_events=ledger)
    assert out["events"] and all(n["reason"].find("never split") < 0 for n in out["needs_reattribution"])


def test_a_re_attribution_that_credits_it_by_its_list_alone_is_refused():
    rows, oid = _verified()
    with pytest.raises(ValueError, match="still credits"):
        rd.reverse(rows, based_on_version=5, at="2026-11-20T00:00:00Z", reason="Never deployed", installation_id=PC_A,
                   ledger_events=[], reattributed=[{"execution_id": "e1", "optimizations": [oid], "layers": []}])


def test_text_takes_tabs_and_up_to_500_characters():
    rows = start()
    assert rd.transition(rows, change(rows, rd.ACCEPTED, reason="a\tb"))["record"]["reason"] == "a\tb"
    with pytest.raises(ValueError, match="one line of plain words"):
        rd.transition(rows, change(rows, rd.ACCEPTED, reason="a\x01b"))
    assert len(rd.transition(rows, change(rows, rd.ACCEPTED, reason="a" * 500))["record"]["reason"]) == 500
    with pytest.raises(ValueError, match="at most 500 characters"):
        rd.transition(rows, change(rows, rd.ACCEPTED, reason="a" * 501))


def test_a_change_at_the_heads_own_time_sorts_one_microsecond_after_it():
    rows = start()
    head_at = rd.head(rows)["at"]
    out = rd.transition(rows, change(rows, rd.ACCEPTED, at_=head_at))
    prev = dt.datetime.fromisoformat(head_at.replace("Z", "+00:00"))
    assert dt.datetime.fromisoformat(out["record"]["at"].replace("Z", "+00:00")) == prev + dt.timedelta(microseconds=1)


def test_a_layer_at_the_same_order_is_not_a_later_layer():
    rows, oid = _verified()
    opt = rd.for_attribution(rows, after=measured(6))
    ledger = at.attribute(run(), measured(10), [opt], local_avoided=estimated(9))["layers"]
    own_order = min(rd._layer_order(e) for e in ledger if str(e["layer"]) == oid)
    for e in ledger:
        if str(e["layer"]) != oid:
            e["layer_order"] = own_order
    out = rd.reverse(rows, based_on_version=5, at="2026-11-20T00:00:00Z", reason="Applied to the wrong item",
                     installation_id=PC_A, ledger_events=ledger)
    assert out["needs_reattribution"] == []
