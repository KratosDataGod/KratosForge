"""Platform prices (``price_native``, ``rate_for``) that the batch 589 mutation run showed no test
pinned (docs/quality/mutation/batch-589.md). Pure: no I/O."""

from __future__ import annotations

import pytest

from fabric_desktop.savings import pricing


def _version(**extra):
    return pricing.scenario(scenario="List", rate_per_cu_hour=0.18, currency="USD",
                            effective_from="2026-01-01T00:00:00+00:00", pricing_model=pricing.PAY_AS_YOU_GO,
                            confidence="confirmed", source="price list", **extra)


def test_each_unit_is_named_in_the_method_and_the_assumption():
    v = _version(rate_per_dbu={"PREMIUM_JOBS_COMPUTE": 0.15}, rate_per_credit=3)
    cu = pricing.price_native(7200, "fabric_cu_seconds", v)
    assert cu["method"] == "CU hours x rate per CU hour"
    assert cu["assumptions"][0] == "List: 0.18 USD per CU hour (pay as you go, confirmed)"
    dbu = pricing.price_native(10, "databricks_dbu", v, sku="PREMIUM_JOBS_COMPUTE")
    assert dbu["method"] == "DBUs x rate per DBU"
    assert dbu["assumptions"][0] == "List: 0.15 USD per DBU (PREMIUM_JOBS_COMPUTE) (pay as you go, confirmed)"
    credit = pricing.price_native(2, "snowflake_credits", v)
    assert credit["method"] == "credits x rate per credit"
    assert credit["assumptions"][0] == "List: 3 USD per credit (pay as you go, confirmed)"


def test_an_unknown_unit_is_refused_by_name():
    with pytest.raises(ValueError, match="isn't priced by a scenario"):
        pricing.price_native(1, "gpu_hours", _version())


def test_a_missing_rate_says_which_one():
    v = _version()
    assert pricing.price_native(1, "databricks_dbu", v, sku="PREMIUM_JOBS_COMPUTE")["reason"] == \
        "The scenario List has no rate per DBU for PREMIUM_JOBS_COMPUTE."
    assert pricing.price_native(1, "databricks_dbu", v)["reason"] == "The scenario List has no rate per DBU for this SKU."
    assert pricing.price_native(1, "snowflake_credits", v)["reason"] == "The scenario List has no rate per credit."


def test_zero_is_priced_at_zero():
    out = pricing.price_native(0, "snowflake_credits", _version(rate_per_credit=3))
    assert out["value"] == 0 and out["quantity"] == 0 and out["rate"] == 3


def test_the_quantity_and_the_rates_keep_six_decimals():
    v = _version(rate_per_dbu={"X": 1.23456789}, rate_per_credit=2.71828182)
    assert v["rate_per_dbu"] == {"X": 1.234568}
    assert v["rate_per_credit"] == 2.718282
    assert pricing.price_native(1, "fabric_cu_seconds", v)["quantity"] == 0.000278
