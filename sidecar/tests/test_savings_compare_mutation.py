"""Kill tests for savings/compare.py (mutation testing batch 632).

Each test pins a word, a rounding, a count or a branch the module's other tests left open."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest

from fabric_desktop import measurement as ms
from fabric_desktop.savings import compare as cmp
from tests.test_savings_compare import NOW, WORKLOAD, card, dbx, fabric, pc, run, snow


def scanned(n: float = 500) -> dict[str, Any]:
    s = snow()
    for q in s["read"]["queries"]:
        q["bytes_scanned"] = n
    return s


def pc_bytes(n: float | None) -> list[dict[str, Any]]:
    return [r | {"bytes": n} for r in pc()]


# ---------------------------------------------------------------- words and numbers

def test_money_text_keeps_two_digits_for_zero_four_for_small_amounts_and_a_code_without_a_symbol():
    assert cmp.money_text(0, "USD") == "$0.00"
    assert cmp.money_text(0.005, "USD") == "$0.0050"
    assert cmp.money_text(0.01, "EUR") == "€0.01"
    assert cmp.money_text(1234.5, "SEK") == "1,234.50 SEK"


@pytest.mark.parametrize("seconds, text", [
    (59.4, "59 s"), (60, "1 min"), (120, "2 min"), (125, "2 min 5 s"), (3599, "59 min 59 s"),
    (3600, "1 h 0 min"), (21540, "5 h 59 min"),
])
def test_duration_at_and_around_its_edges(seconds, text):
    assert cmp.duration(seconds) == text


def test_size_text_below_a_kilobyte_is_whole_bytes():
    assert cmp.size_text(999.7) == "999 bytes"
    assert cmp.size_text(1000) == "1.0 KB"


def test_and_joins_one_two_and_three_names():
    assert cmp._and(["a"]) == "a"
    assert cmp._and(["a", "b"]) == "a and b"
    assert cmp._and(["a", "b", "c"]) == "a, b and c"


# ---------------------------------------------------------------- shapes

def test_a_figure_refuses_unknown_without_a_reason_and_known_without_a_value():
    with pytest.raises(ValueError, match="An unknown figure says why it isn't known."):
        cmp._figure(ms.UNKNOWN, None, "seconds")
    with pytest.raises(ValueError, match="A known figure has a value; use Unknown with a reason instead."):
        cmp._figure(ms.MEASURED, None, "seconds")


def test_a_figure_defaults_to_no_runs_and_an_empty_period_and_keeps_its_assumptions():
    fig = cmp._figure(ms.MEASURED, 1.0, "seconds")
    assert fig["runs"] == 0 and fig["runs_total"] == 0 and fig["period"] == {} and fig["assumptions"] == []
    fig = cmp._figure(ms.ESTIMATED, 1.0, "seconds", assumptions=["One"], period={"days": 7})
    assert fig["assumptions"] == ["One"] and fig["period"] == {"days": 7}
    out = run(databricks=dbx(connected=False))
    db = card(out, "databricks")["figure"]
    assert db["runs"] == 0 and db["runs_total"] == 0


# ---------------------------------------------------------------- this PC

def test_this_pc_says_whether_it_had_no_runs_or_runs_without_a_time():
    none = card(run(pc_runs=[]), "pc")["figure"]
    assert none["reason"] == "No run of this workload on this PC in the period."
    timeless = card(run(pc_runs=[r | {"seconds": None} for r in pc(2)]), "pc")
    assert timeless["figure"]["reason"] == "The runs on this PC didn't record their time."
    assert timeless["figure"]["runs"] == 0 and timeless["figure"]["runs_total"] == 2


def test_this_pc_rounds_to_three_places_and_says_which_details_some_runs_lacked():
    runs = pc(3)
    runs[0]["cpu_seconds"] = None
    runs[1]["seconds"] = 252.123456
    runs[2]["peak_bytes"] = 3.1e9 + 0.12345
    c = card(run(pc_runs=runs), "pc")
    assert c["figure"]["value"] == 252.041
    cpu, mem = c["details"]
    assert cpu["reason"] == "Recorded for 2 of 3 runs." and cpu["value"] == 580.0
    assert mem["reason"] == "" and mem["value"] == round((3 * 3.1e9 + 0.12345) / 3, 3)
    assert c["input"] == "12.4 M rows read"


def test_this_pc_without_rows_says_not_recorded():
    c = card(run(pc_runs=[r | {"rows": None} for r in pc()]), "pc")
    assert c["input"] == "Not recorded"
    c = card(run(pc_runs=[r | {"rows": None} for r in pc(2)] + pc(1)), "pc")
    assert c["input"] == "12.4 M rows read"


# ---------------------------------------------------------------- Fabric

def test_fabric_says_its_definition_and_scope_or_that_they_are_not_recorded():
    assert card(run(), "fabric")["matched_by"] == (
        "3 runs of the same workload, definition v12, input scope regular load.")
    bare = WORKLOAD | {"definition_version": None, "input_scope": None}
    out = cmp.compare(bare, pc_runs=pc(), fabric_runs=fabric(), now=NOW)
    assert card(out, "fabric")["matched_by"] == (
        "Runs of the same workload, definition not recorded, input scope not recorded.")


def test_fabric_rounds_its_figure_to_three_places():
    runs = fabric(1)
    runs[0]["cu"]["value"] = 2880.123456
    assert card(run(fabric_runs=runs), "fabric")["figure"]["value"] == 2880.123


def test_fabric_runs_partly_checked_for_volume_are_counted_in_words():
    runs = fabric(2)
    runs[1]["rows"] = None
    fab = card(run(fabric_runs=runs), "fabric")
    assert fab["volume"]["status"] == "partly"
    assert fab["input"] == "12.1 M rows. 1 of 2 runs within 25% of this PC's runs."


def test_fabric_runs_none_checked_for_volume_say_the_check_didnt_run():
    fab = card(run(fabric_runs=fabric(rows=None)), "fabric")
    assert fab["volume"]["status"] == "not_run"
    assert fab["input"] == "Not recorded, so the volume check didn't run."
    fab = card(run(pc_runs=[r | {"rows": None} for r in pc()]), "fabric")
    assert fab["volume"]["status"] == "not_run"
    assert fab["input"] == "12.1 M rows. The volume check didn't run."


# ---------------------------------------------------------------- Databricks

def test_databricks_rounds_its_figure_to_six_places():
    d = dbx()
    for r in d["read"]["runs"]:
        r["dbu"] = 1.42123456
    db = card(run(databricks=d), "databricks")
    assert db["figure"]["value"] == round(1.42123456, 6) != round(1.42123456, 7)


# ---------------------------------------------------------------- Snowflake

def test_snowflake_names_its_warehouses_only_when_there_are_some():
    assert card(run(), "snowflake")["matched_by"] == "Queries tagged kf:daily-sales on warehouse REPORTING_XS. 3 runs."
    s = snow()
    for q in s["read"]["queries"]:
        q["warehouse"] = None
    assert card(run(snowflake=s), "snowflake")["matched_by"] == "Queries tagged kf:daily-sales. 3 runs."


def test_snowflake_credits_that_cant_be_worked_out_give_their_reasons():
    s = snow()
    for i, q in enumerate(s["read"]["queries"]):
        q["credits"] = None
        q["reason"] = "No size." if i else None
    sf = card(run(snowflake=s), "snowflake")
    assert sf["status"] == cmp.UNKNOWN
    assert sf["figure"]["reason"] == "The credits of these queries can't be worked out: No size. not known"


def test_snowflake_rounds_its_figure_to_six_places():
    s = snow()
    for q in s["read"]["queries"]:
        q["credits"] = 0.27123456
    assert card(run(snowflake=s), "snowflake")["figure"]["value"] == round(0.27123456, 6) != round(0.27123456, 7)


def test_snowflake_bytes_scanned_are_checked_against_this_pcs_runs():
    assert card(run(snowflake=scanned(), pc_runs=pc_bytes(500)), "snowflake")["input"] == (
        "500 bytes scanned. Within 25% of this PC's runs.")
    assert card(run(snowflake=scanned(), pc_runs=pc_bytes(5000)), "snowflake")["input"] == (
        "500 bytes scanned. It read 500 input bytes and this run read 5000, more than 25% apart, so it read "
        "different data.")
    assert card(run(snowflake=scanned()), "snowflake")["input"] == "500 bytes scanned. The volume check didn't run."
    assert card(run(), "snowflake")["input"] == "Not recorded, so the volume check didn't run."


# ---------------------------------------------------------------- more edges

def test_a_rate_exactly_1e_9_of_a_cent_off_is_written_out_in_full():
    edge = 1.0000000000000001e-11
    assert abs(edge * 100 - round(edge * 100)) == 1e-9
    # A rate under half a millionth would be written "$0.", the point left bare by rstrip("0"). No priced card
    # can show one: pricing keeps a rate to six places, so such a rate is 0 and written "$0.00".
    assert cmp.rate_text(edge, "USD") == "$0."
    assert cmp.rate_text(1e-7, "USD") == "$0."


def test_rows_text_at_a_million_and_plural_at_one():
    assert cmp.rows_text(1e6) == "1.0 M rows"
    assert cmp.rows_text(999_999.4) == "999,999 rows"
    assert cmp._plural(1, "run") == "1 run"
    assert cmp._plural(0, "run") == "0 runs"


def test_a_zero_figure_is_a_number_and_a_negative_one_is_not():
    assert cmp._num(0) == 0.0
    assert cmp._num(-0.001) is None


def test_runs_exactly_at_the_periods_start_and_end_are_in_it():
    edges = [pc(1)[0] | {"at": (NOW - dt.timedelta(days=30)).isoformat()}, pc(1)[0] | {"at": NOW.isoformat()}]
    assert card(run(pc_runs=edges), "pc")["matched_by"] == "2 runs of the workload here."


def test_fabric_partly_checked_counts_the_runs_that_passed():
    runs = fabric(3)
    runs[2]["rows"] = None
    assert card(run(fabric_runs=runs), "fabric")["input"] == (
        "12.1 M rows. 2 of 3 runs within 25% of this PC's runs.")


def test_fabric_cu_hours_divide_by_3600():
    runs = fabric(1)
    runs[0]["cu"]["value"] = 3619
    assert card(run(fabric_runs=runs), "fabric")["sub"] == "1.01 CU hours"


def test_databricks_names_a_sku_or_says_it_wasnt_recorded_and_rounds_what_it_prices():
    d = dbx()
    d["read"]["runs"][0]["sku"] = ""
    d["read"]["runs"][1]["dbu"] = 1.42123456
    db = card(run(databricks=d), "databricks")
    assert db["sub"] == "SKU not recorded, JOBS_COMPUTE"
    assert db["priced"] == [{"sku": "", "amount": round(1.42 / 3, 6)},
                            {"sku": "JOBS_COMPUTE", "amount": round((1.42 + 1.42123456) / 3, 6)}]
    assert db["priced"][1]["amount"] != round((1.42 + 1.42123456) / 3, 7)


def test_snowflake_without_seconds_counts_none_keeps_its_assumptions_and_rounds_what_it_prices():
    s = snow()
    for q in s["read"]["queries"]:
        q["seconds"] = None
        q["credits"] = 0.27123456
    sf = card(run(snowflake=s), "snowflake")
    assert sf["figure"]["method"] == "Warehouse time 0 s × 1 credit per hour"
    assert sf["figure"]["assumptions"] == ["Cloud services credits aren't counted."]
    assert sf["priced"] == [{"sku": "", "amount": round(0.27123456, 6)}] != [{"sku": "", "amount": round(0.27123456, 7)}]


# ---------------------------------------------------------------- the closing sentence's order

def tied(fabric_cu: float, dbu: float) -> str:
    runs = fabric()
    for r in runs:
        r["cu"]["value"] = fabric_cu
    d = dbx()
    for r in d["read"]["runs"]:
        r["dbu"] = dbu
    return run(fabric_runs=runs, databricks=d, snowflake=snow(connected=False))["comparison"]["text"]


def test_amounts_equal_as_shown_keep_the_platforms_order_even_when_the_later_one_is_lower():
    # $0.144 and $0.141: both $0.14, so Fabric comes first although Databricks is lower.
    assert tied(2880, 0.94).startswith(
        "At these prices, the Fabric estimate ($0.14) and the Databricks figure ($0.14) are the same.")
    # $0.001239 and $0.001231: both $0.0012, the same at four places.
    assert tied(24.78, 0.001231 / 0.15).startswith(
        "At these prices, the Fabric estimate ($0.0012) and the Databricks figure ($0.0012) are the same.")
