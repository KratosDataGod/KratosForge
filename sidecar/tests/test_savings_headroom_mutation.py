"""Kill tests for savings/headroom.py (mutation testing batch 631).

Each test pins a refusal, a rounding, a label or a count the module's other tests left open."""

from __future__ import annotations

import copy
import datetime as dt
from typing import Any

import pytest

from fabric_desktop import measurement as ms
from fabric_desktop.savings import headroom as hr
from fabric_desktop.savings import pricing as pr
from tests.test_savings_headroom import CAP, F2, LIST, PERIOD, hourly, one, row, run, span, t


def go(usage: Any = (), runs: Any = (), skus: Any = None, **kw: Any) -> dict[str, Any]:
    skus = [span(CAP, "F2")] if skus is None else skus
    return hr.headroom(list(usage) if isinstance(usage, tuple) else usage,
                       list(runs) if isinstance(runs, tuple) else runs, skus, **({"period": PERIOD} | kw))


def change(rid: str, new: str | None, old: str | None, by: float, after: float) -> dict[str, Any]:
    return {"record_id": rid, "setting": "sku", "scope_id": CAP, "new_json": new, "old_json": old,
            "changed_by_time": t(by), "changed_after": t(after)}


# ---------------------------------------------------------------- refusals

@pytest.mark.parametrize("kw, words", [
    ({"usage": "rows"}, "The usage must be a list of fdopt_cu_usage timepoint rows."),
    ({"usage": ["row"]}, "Each usage row must be an fdopt_cu_usage row (a dict)."),
    ({"usage": [row(CAP, 0, 1, 5, cls="Guess")]}, "is classified 'Guess'; it must be Measured, Estimated or Unknown."),
    ({"skus": "spans"}, "The SKU spans must be a list (sku_spans builds them from capacity history)."),
    ({"skus": ["span"]}, "Each SKU span must be a dict with capacity_id, sku, from and to."),
    ({"skus": [span(CAP, "")]}, "A SKU span needs its capacity_id and its sku."),
    ({"skus": [span("", "F2")]}, "A SKU span needs its capacity_id and its sku."),
    ({"runs": "runs"}, "The runs must be a list of attribution.attribute or accruals.accrue results."),
    ({"runs": ["run"]}, "Each run must be an attribution or accrual result with its execution_id."),
    ({"runs": [{"execution_id": ""}]}, "Each run must be an attribution or accrual result with its execution_id."),
    ({"period": "today"}, "The period is {'start', 'end'}."),
    ({"period": {"start": "x", "end": t(1)}}, "The period's start isn't a time: 'x'."),
    ({"period": {"start": t(1), "end": t(1)}}, "The period ends before it starts."),
])
def test_bad_input_is_refused_in_a_sentence(kw, words):
    with pytest.raises(ValueError) as err:
        go(**kw)
    assert words in str(err.value)


def test_a_runs_classification_and_figure_must_agree():
    bad = run("e1", 1) | {"net_classification": "Guess"}
    with pytest.raises(ValueError, match="is classified 'Guess'; it must be Measured, Estimated or Unknown."):
        go(runs=[bad])
    bad = run("e1", 1) | {"net_cu_hours": None}
    with pytest.raises(ValueError, match="a known figure has a number and an unknown one has none"):
        go(runs=[bad])


def test_sku_history_is_checked_row_by_row():
    with pytest.raises(ValueError, match="The SKU history must be a list of fdcap_change rows."):
        hr.sku_spans("rows")
    with pytest.raises(ValueError, match="Each SKU history row must be an fdcap_change row"):
        hr.sku_spans(["row"])
    with pytest.raises(ValueError, match="SKU history row r1 doesn't name its capacity."):
        hr.sku_spans([change("r1", '"F2"', None, 0, 0) | {"scope_id": ""}])
    with pytest.raises(ValueError, match="SKU history for capacity cap-a goes back in time at row r2."):
        hr.sku_spans([change("r1", '"F2"', None, 5, 5), change("r2", '"F4"', '"F2"', 6, 4)])


def test_a_sku_change_read_at_the_same_moment_it_was_last_seen_is_fine():
    spans = hr.sku_spans([change("r1", '"F2"', None, 5, 5), change("r2", '"F4"', '"F2"', 6, 5)])
    assert [(s["sku"], s["from"], s["to"]) for s in spans] == [("F2", t(5), t(5)), ("F4", t(6), None)]


def test_a_chain_of_three_skus_is_checked_against_the_next_row():
    spans = hr.sku_spans([change("r1", '"F2"', None, 0, 0), change("r2", '"F4"', '"F2"', 2, 1),
                          change("r3", '"F8"', '"F4"', 4, 3)])
    assert [s["sku"] for s in spans] == ["F2", "F4", "F8"]


def test_overlapping_spans_of_one_sku_are_fine_and_of_two_are_named():
    same = [span(CAP, "F2", -100, 2), span(CAP, "F2", 1) | {"source": "other"}]
    assert one(go(hourly(CAP, [100] * 4), skus=same))["status"] == hr.COMPLETE
    with pytest.raises(ValueError) as err:
        go(hourly(CAP, [100] * 4), skus=[span(CAP, "F2", -100, 2), span(CAP, "F4", 1)])
    assert str(err.value) == ("Capacity cap-a has SKU spans that overlap with different SKUs (F2 and F4 from "
                              f"{t(1)}); a capacity has one SKU at a time.")


def test_overlapping_timepoints_are_named_by_both_windows():
    with pytest.raises(ValueError) as err:
        go([row(CAP, 0, 2, 5), row(CAP, 1, 3, 5)])
    z = [t(h) for h in range(4)]
    assert str(err.value) == (f"Capacity cap-a has timepoints that overlap ({z[0]} to {z[2]} and {z[1]} to {z[3]}). "
                              "Import timepoint windows, not operations.")


# ---------------------------------------------------------------- what comes back

def test_a_measured_row_with_no_figure_is_unknown_not_an_error():
    c = one(go([row(CAP, 0, 1, None)]))
    assert c["timepoints"][0]["used_cu_seconds"] is None


def test_a_runs_events_without_a_capacity_are_passed_over():
    r = run("e1", 1.5) | {"events": [{"capacity_id": CAP}, {"layer": "x"}, "not an event"]}
    out = go(hourly(CAP, [100] * 4), [r])
    assert out["unplaced"] == [] and one(out)["timepoints"][1]["runs"] == ["e1"]


def test_the_same_run_given_twice_counts_once():
    r = run("e1", 1.5)
    out = go(hourly(CAP, [100] * 4), [r, copy.deepcopy(r)])
    assert one(out)["timepoints"][1]["runs"] == ["e1"]


def test_runs_outside_the_period_are_counted():
    out = go(hourly(CAP, [100] * 4), [run("e1", 1.5), run("e2", 10), run("e3", 11)])
    assert out["outside_period"]["runs"] == 2


def test_a_timepoint_lists_its_sources_and_its_label():
    c = one(go([row(CAP, 0, 1, 100), row(CAP, 1, 2, 100) | {"source": ""}, row(CAP, 2, 3, None, ms.UNKNOWN)]))
    tps = c["timepoints"]
    assert tps[0]["sources"] == ["Capacity Metrics export"] and tps[1]["sources"] == []
    assert [tp["label"] for tp in tps] == ["Estimated", "Estimated", "Unknown"]


def test_figures_are_rounded_to_six_places():
    # A run whose CU avoided isn't already rounded, so its CU seconds have more than six places.
    r = {"execution_id": "e1", "at": t(0.5), "capacity_id": CAP, "net_cu_hours": 1 / 7,
         "net_classification": ms.ESTIMATED, "net_includes_overhead": True}
    c = one(go([row(CAP, 0, 1, 1000 / 3)], [r]))
    tp = c["timepoints"][0]
    assert tp["used_cu_seconds"] == round(1000 / 3, 6)
    assert tp["avoided_cu_seconds"] == round(3600 / 7, 6) == tp["headroom_gained_cu_seconds"]
    assert tp["utilization_if_not_avoided_pct"] == round((1000 / 3 + 3600 / 7) / F2 * 100, 6)
    assert c["peak"]["as_observed"]["value"] == round(1000 / 3 / F2 * 100, 6)
    third = one(go([row(CAP, 0, 1, 100)], skus=[span(CAP, "F2", -100, 1 / 3), span(CAP, "F2", 1 / 3)]))
    assert third["timepoints"][0]["limit_cu_seconds"] == round(third["timepoints"][0]["limit_cu_seconds"], 6)


def test_the_peak_gain_is_the_gap_between_the_peaks_not_the_largest_gain():
    usage = [row(CAP, 0, 1, 0.5 * F2), row(CAP, 1, 2, 0.1 * F2)]
    c = one(go(usage, [run("e1", 1.5, avoided=0.6)], period={"start": t(0), "end": t(2)}))
    assert c["peak"]["as_observed"]["value"] == pytest.approx(50)
    assert c["peak"]["if_not_avoided"]["value"] == pytest.approx(50)
    assert c["peak"]["headroom_gained"]["value"] == 0


def test_an_unknown_figure_is_not_complete_and_says_why():
    c = one(go(capacity_ids=[CAP]))
    f = c["peak"]["as_observed"]
    assert f["complete"] is False and f["value"] is None
    assert f["reason"] == "No timepoints were imported for this capacity in the period."
    unknown = one(go([row(CAP, 0, 1, None, ms.UNKNOWN)]))["peak"]["as_observed"]
    assert unknown["reason"].startswith("No timepoint of this capacity has its use, SKU limit and CU avoided")


def test_missing_windows_are_counted_in_words():
    one_gap = one(go(hourly(CAP, [100] * 3)))
    assert one_gap["reason"] == "1 window of the period has no timepoints."
    two = one(go([row(CAP, 1, 2, 100), row(CAP, 2, 3, 100)]))
    assert two["reason"] == "2 windows of the period have no timepoints."


def test_a_capacitys_sku_spans_say_when_they_end_and_where_they_came_from():
    c = one(go(hourly(CAP, [100] * 4), skus=[span(CAP, "F2", -100, 2), span(CAP, "F4", 2)]))
    assert c["sku_spans"] == [{"sku": "F2", "from": t(-100), "to": t(2),
                               "source": "entered"},
                              {"sku": "F4", "from": t(2), "to": None, "source": "entered"}]


def test_a_sku_that_only_touches_a_timepoints_edge_isnt_in_it():
    c = one(go(hourly(CAP, [100] * 4), skus=[span(CAP, "F2", -100, 1), span(CAP, "F4", 1)]))
    assert [tp["skus"] for tp in c["timepoints"]] == [["F2"], ["F4"], ["F4"], ["F4"]]


def test_a_partly_priced_value_says_what_it_leaves_out():
    later = pr.scenario(scenario=LIST, rate_per_cu_hour=0.18, currency="USD", effective_from=t(2),
                        pricing_model=pr.PAY_AS_YOU_GO, confidence="confirmed", source="sheet")
    c = one(go(hourly(CAP, [100] * 4), [run("e1", 0.5), run("e2", 2.5)], versions=[later], scenario=LIST))
    value = c["capacity_value"]
    assert value["total"]["value"] is not None and value["total"]["complete"] is False
    assert value["text"].endswith(f" {value['total']['reason']}.")
    whole = one(go(hourly(CAP, [100] * 4), [run("e2", 2.5)], versions=[later], scenario=LIST))["capacity_value"]
    assert whole["text"].endswith("billing change.")



def test_back_in_time_names_the_row_that_went_back():
    with pytest.raises(ValueError, match="goes back in time at row r3."):
        hr.sku_spans([change("r1", '"F2"', None, 0, 0), change("r2", '"F4"', '"F2"', 5, 1),
                      change("r3", '"F8"', '"F4"', 6, 4)])


def test_a_span_of_no_length_is_refused():
    with pytest.raises(ValueError, match="The F2 span of capacity cap-a ends before it starts."):
        go(skus=[span(CAP, "F2", 1, 1)])


def test_a_span_one_microsecond_short_still_covers_the_timepoint():
    end = (dt.datetime.fromisoformat(t(1)) - dt.timedelta(microseconds=1)).isoformat()
    c = one(go([row(CAP, 0, 1, 100)], skus=[span(CAP, "F2", -100) | {"to": end}], period={"start": t(0), "end": t(1)}))
    assert c["timepoints"][0]["limit_cu_seconds"] == pytest.approx(F2, abs=1e-5)


def test_runs_on_the_edges_of_the_period_and_of_timepoints():
    out = go(hourly(CAP, [100] * 4), [run("e0", 0), run("e1", 1), run("e4", 4)])
    c = one(out)
    assert [tp["runs"] for tp in c["timepoints"]] == [["e0"], ["e1"], [], []]
    assert out["outside_period"]["runs"] == 1


def test_a_run_on_a_sku_boundary_is_priced_at_the_sku_that_starts_there():
    any_sku = pr.scenario(scenario=LIST, rate_per_cu_hour=0.18, currency="USD", effective_from=t(-100),
                          pricing_model=pr.PAY_AS_YOU_GO, confidence="confirmed", source="sheet")
    both = one(go(hourly(CAP, [100] * 4), [run("e1", 2)], skus=[span(CAP, "F2", -100, 2), span(CAP, "F4", 2)],
                  versions=[any_sku], scenario=LIST))
    assert [r["sku"] for r in both["capacity_value"]["runs"]] == ["F4"]
    ended = one(go(hourly(CAP, [100] * 4), [run("e1", 2)], skus=[span(CAP, "F2", -100, 2)],
                   versions=[any_sku], scenario=LIST))
    assert [r["sku"] for r in ended["capacity_value"]["runs"]] == [None]
