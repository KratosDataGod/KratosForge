"""Realized savings (savings/realized.py): the input checks and edge cases the other tests don't reach.

A period given as a pair, malformed periods and times, billing rows without a figure, unit or
currency, an action that doesn't name its billing resource, a SKU history value that isn't JSON,
a period that is short of billing by part of a day, and allocation and net-benefit inputs that
are the wrong kind or outside the after period."""

from __future__ import annotations

import json

import pytest

from fabric_desktop import measurement as ms
from fabric_desktop.savings import realized as rz
from tests.test_savings_realized import (
    AFTER, AT, BEFORE, BILL_F64_TO_F32, CHANGE, DAY, F32_DAY, F64_DAY, action, all_costs, avoided, bill,
    billing_action, cost, day, days, realized,
)


# ---- periods and times


def test_periods_given_as_start_end_pairs_count_the_same_as_dicts():
    as_dicts = rz.realize(action(), BILL_F64_TO_F32, BEFORE, AFTER, changes=[CHANGE])
    as_pairs = rz.realize(action(), BILL_F64_TO_F32, (BEFORE["start"], BEFORE["end"]),
                          [AFTER["start"], AFTER["end"]], changes=[CHANGE])
    assert as_pairs["realized"] is True
    assert as_pairs["realized_savings"]["value"] == pytest.approx(as_dicts["realized_savings"]["value"])
    assert as_pairs["before"] == as_dicts["before"] and as_pairs["after"] == as_dicts["after"]


@pytest.mark.parametrize("period", ["2026-11-01", ("2026-11-01T00:00:00Z",), None, 7])
def test_a_period_that_isnt_a_start_and_an_end_is_refused(period):
    with pytest.raises(ValueError, match="The before period needs a start and an end"):
        rz.realize(action(), BILL_F64_TO_F32, period, AFTER, changes=[CHANGE])


def test_a_period_whose_start_isnt_a_time_is_refused_by_name():
    with pytest.raises(ValueError, match="The after period's start isn't a time: 'next week'"):
        rz.realize(action(), BILL_F64_TO_F32, BEFORE, {"start": "next week", "end": AFTER["end"]}, changes=[CHANGE])


# ---- billing rows


def _with(row, **kw):
    return [r if r["key"] != row["key"] else row | kw for r in BILL_F64_TO_F32]


def test_a_billing_row_without_a_cost_figure_is_refused_by_its_key():
    row = BILL_F64_TO_F32[0]
    with pytest.raises(ValueError, match=f"Billing row {row['key']} has no cost figure"):
        rz.realize(action(), _with(row, cost=None), BEFORE, AFTER, changes=[CHANGE])


def test_a_billed_cu_figure_in_cu_seconds_is_refused_not_converted():
    row = BILL_F64_TO_F32[2]
    cu = row["cu"] | {"unit": ms.CU_SECONDS, "value": F64_DAY * 3600}
    with pytest.raises(ValueError, match=f"Billing row {row['key']} gives its billed CU in {ms.CU_SECONDS}, "
                                         f"not {ms.CU_HOURS}"):
        rz.realize(action(), _with(row, cu=cu), BEFORE, AFTER, changes=[CHANGE])


@pytest.mark.parametrize("currency", [None, ""])
def test_a_billing_row_without_a_currency_is_refused(currency):
    row = BILL_F64_TO_F32[0]
    with pytest.raises(ValueError, match=f"Billing row {row['key']} has no currency"):
        rz.realize(action(), _with(row, cost=row["cost"] | {"currency": currency}), BEFORE, AFTER, changes=[CHANGE])


def test_a_lowercase_currency_is_read_as_the_same_currency():
    rows = [r | {"cost": r["cost"] | {"currency": "usd"}} if i % 2 else r for i, r in enumerate(BILL_F64_TO_F32)]
    out = rz.realize(action(), rows, BEFORE, AFTER, changes=[CHANGE])
    assert out["realized"] is True and out["currency"] == "USD"


# ---- the action


@pytest.mark.parametrize("billing_id", [None, "", "   "])
def test_an_action_that_doesnt_name_its_billing_resource_is_refused(billing_id):
    with pytest.raises(ValueError, match="Action act-1 doesn't name the capacity's billing resource id"):
        rz.realize(action(billing_capacity_id=billing_id), BILL_F64_TO_F32, BEFORE, AFTER, changes=[CHANGE])


def test_a_sku_history_value_that_isnt_json_is_read_as_the_text_itself():
    change = CHANGE | {"old_json": "f64", "new_json": " F32 "}  # written by hand, not as JSON strings
    out = rz.realize(action(), BILL_F64_TO_F32, BEFORE, AFTER, changes=[change])
    assert out["sku"]["old"] == "F64" and out["sku"]["new"] == "F32"
    assert out["realized"] is True
    assert out["realized_savings"]["value"] == pytest.approx(7 * F32_DAY * 0.18)


def test_an_empty_old_sku_means_there_is_nothing_to_compare_with():
    change = CHANGE | {"old_json": json.dumps("")}
    out = rz.realize(action(), BILL_F64_TO_F32, BEFORE, AFTER, changes=[change])
    assert out["realized"] is False and out["sku"]["old"] is None
    assert "no earlier SKU" in out["reason"]


# ---- coverage of the periods


def test_a_period_short_by_part_of_a_day_says_how_much_without_listing_days():
    """Every day has a row, but day 12 is billed for 12 hours only: the gap is half a day, and no
    whole day is missing, so no dates are listed."""
    half = bill(12, F32_DAY / 2)
    half["end"] = (day(12) + DAY / 2).isoformat()
    rows = days(1, 7, F64_DAY) + days(9, 11, F32_DAY) + [half] + days(13, 15, F32_DAY)
    out = rz.realize(billing_action(), rows, BEFORE, AFTER)
    assert out["realized"] is False
    assert "for 0.5 days of the after period. A missing day" in out["reason"]
    assert "(2026-" not in out["reason"]


def test_more_than_ten_missing_days_are_cut_off_with_and_more():
    before = {"start": "2026-10-01T00:00:00Z", "end": "2026-10-15T00:00:00Z"}
    after = {"start": "2026-10-15T00:00:00Z", "end": "2026-10-29T00:00:00Z"}
    rows = [bill(n, F64_DAY) for n in range(1, 3)]  # November rows only: October has none
    out = rz.realize(billing_action(), rows, before, after)
    assert out["realized"] is False
    listed = out["reason"].split(" (", 1)[1].split(")", 1)[0]
    assert listed.endswith(", and more")
    assert listed.split(", and more")[0].split(", ") == [f"2026-10-{d:02d}" for d in range(1, 11)]


# ---- allocation


def test_a_cu_avoided_figure_that_isnt_cu_is_refused():
    out = rz.realize(action(optimization_ids=["a"]), BILL_F64_TO_F32, BEFORE, AFTER, changes=[CHANGE])
    money = ms.make(ms.MEASURED, "fabric_job_cu_avoided", ms.CURRENCY, 5.0, currency="USD", source="bill",
                    collected_at=AT, period_start=AFTER["start"], period_end=AFTER["end"])
    with pytest.raises(ValueError, match="The CU avoided for optimization a isn't in CU hours or CU seconds"):
        rz.allocate(out, {"a": money})


def test_a_cu_avoided_figure_outside_the_after_period_is_refused():
    out = rz.realize(action(optimization_ids=["a"]), BILL_F64_TO_F32, BEFORE, AFTER, changes=[CHANGE])
    early = ms.make(ms.MEASURED, "fabric_job_cu_avoided", ms.CU_HOURS, 5.0, source="Capacity Metrics export",
                    collected_at=AT, period_start=BEFORE["start"], period_end=AFTER["end"])
    with pytest.raises(ValueError, match="The CU avoided for optimization a isn't inside the after period"):
        rz.allocate(out, {"a": early})


def test_an_optimization_that_measured_no_cu_avoided_gets_no_share_and_says_why():
    out = rz.realize(action(optimization_ids=["a", "b"]), BILL_F64_TO_F32, BEFORE, AFTER, changes=[CHANGE])
    split = rz.allocate(out, {"a": avoided(0.0), "b": avoided(2.0)})
    assert split["split"] is True
    assert [r["optimization_id"] for r in split["allocations"]] == ["b"]
    assert split["allocations"][0]["share"]["value"] == pytest.approx(out["realized_savings"]["value"])
    assert split["left_out"] == [{"optimization_id": "a", "reason": "Its measured CU avoided is 0."}]


def test_cu_avoided_in_cu_seconds_weighs_the_same_as_in_cu_hours():
    out = rz.realize(action(optimization_ids=["a", "b"]), BILL_F64_TO_F32, BEFORE, AFTER, changes=[CHANGE])
    secs = ms.make(ms.MEASURED, "fabric_job_cu_avoided", ms.CU_SECONDS, 3600.0, source="Capacity Metrics export",
                   collected_at=AT, period_start=AFTER["start"], period_end=AFTER["end"])
    split = rz.allocate(out, {"a": secs, "b": avoided(1.0)})
    a, b = (r["share"]["value"] for r in split["allocations"])
    assert a == pytest.approx(b) and a + b == pytest.approx(out["realized_savings"]["value"])


# ---- net benefit


def test_a_cost_given_in_cu_hours_is_refused_as_not_money():
    cu = ms.make(ms.MEASURED, "cost", ms.CU_HOURS, 3.0, source="sync log", collected_at=AT,
                 period_start=AFTER["start"], period_end=AFTER["end"])
    costs = all_costs(sync_overhead={"category": "sync_overhead", "cost": cu})
    with pytest.raises(ValueError, match=r"Cost \d+ \(sync_overhead\) isn't money; turn CU into money with a bill"):
        rz.net_benefit(realized(), costs)


def test_a_zero_cost_in_another_currency_is_still_refused():
    with pytest.raises(ValueError, match=r"is in EUR, but the bill is in USD"):
        rz.net_benefit(realized(), all_costs(kratosforge=cost("kratosforge", 0.0, currency="EUR")))


def test_rows_without_a_meter_day_slot_are_kept_by_their_key():
    no_slot = [r | {"slot": None} for r in BILL_F64_TO_F32]
    out = rz.realize(action(), no_slot, BEFORE, AFTER, changes=[CHANGE])
    assert out["realized"] is True
    assert out["billed_before"]["rows"] == 7 and out["billed_after"]["rows"] == 7
    assert out["realized_savings"]["value"] == pytest.approx(7 * F32_DAY * 0.18)
