"""OE-012: tables in different lakehouses with the same columns and row count (X-ray table stats)."""

from __future__ import annotations

import deltalake
import polars as pl
from test_opportunities import WS

from fabric_desktop import maintenance
from fabric_desktop.opportunities import model, xray_bridge

OTHER = "99999999-2222-3333-4444-555555555555"


def _t(lh: str, table: str = "orders", rows: int | None = 5000, fp: str | None = "fp1", ws: str = WS["id"]) -> dict:
    return {"workspace_id": ws, "workspace_name": "Sales" if ws == WS["id"] else "Other", "lakehouse_id": lh,
            "lakehouse_name": lh.title(), "schema": "dbo", "table": table, "rows": rows, "bytes": 100, "files": 2,
            "schema_fp": fp, "columns": 4, "last_write": "2026-12-20T00:00:00+00:00", "version": int(lh.encode().hex(), 16) % 97}


def _dups(*stats) -> list[dict]:
    return [o for o in xray_bridge.from_xray({"scanned": "2026-12-27T10:00:00+00:00", "findings": [],
                                              "table_stats": list(stats)}) if o["rule"] == "OE-DUP-TABLE"]


def test_same_columns_and_rows_in_two_lakehouses_are_possible_copies_with_no_saving_claimed():
    (o,) = _dups(_t("bronze"), _t("silver", "orders_copy"))
    assert o["title"] == "2 tables in different lakehouses look like copies of each other"
    assert o["current"] == "Bronze / dbo.orders, Silver / dbo.orders_copy have the same columns and the same 5,000 rows."
    assert (o["category"], o["action"], o["confidence"]) == ("duplicate_processing", "consolidate", "medium")
    assert o["evidence"][0]["text"] == ("2 tables in 2 lakehouses have the same 4 columns (names and types) and the "
                                        "same 5,000 rows")
    assert o["affects"] == [] and o["impact"]["basis"] == "storage" and model.problems(o) == []
    assert [i["item_id"] for i in o["next_step"]["items"]] == ["bronze", "silver"]


def test_other_workspaces_lower_confidence_and_say_why():
    (o,) = _dups(_t("bronze"), _t("prod", ws=OTHER))
    assert o["confidence"] == "low" and o["evidence"][-1]["kind"] == "other_workspaces"


def test_one_lakehouse_other_columns_other_counts_small_or_unknown_tables_arent_copies():
    assert _dups(_t("bronze"), _t("bronze", "orders_v2")) == []
    assert _dups(_t("bronze"), _t("silver", fp="fp2")) == []
    assert _dups(_t("bronze"), _t("silver", rows=5001)) == []
    assert _dups(_t("bronze", rows=999), _t("silver", rows=999)) == []
    assert _dups(_t("bronze", rows=None), _t("silver", rows=None)) == []
    assert _dups(_t("bronze", fp=None), _t("silver", fp=None)) == []
    assert _dups(_t("bronze", rows=True), _t("silver", rows=True)) == []
    assert _dups("junk", _t("bronze")) == []
    assert len(_dups(_t("bronze", rows=1000), _t("silver", rows=1000))) == 1


def test_the_same_tables_keep_their_id_and_past_twenty_the_rest_are_counted():
    a = _dups(_t("bronze"), _t("silver"))[0]["id"]
    assert _dups(_t("silver"), _t("bronze"))[0]["id"] == a
    (o,) = _dups(*[_t(f"lh{i:02d}") for i in range(22)])
    assert len(o["evidence"][0]["detail"]["tables"]) == 20
    assert o["evidence"][1]["text"] == "2 more tables weren't listed, because only the first 20 are."
    assert o["current"].endswith("and 19 more have the same columns and the same 5,000 rows.")


def test_health_reads_rows_and_a_column_fingerprint_that_ignores_case_and_order(tmp_path):
    a, b, c = (str(tmp_path / n) for n in "abc")
    deltalake.write_deltalake(a, pl.DataFrame({"id": [1, 2, 3], "Name": ["x", "y", "z"]}).to_arrow())
    deltalake.write_deltalake(a, pl.DataFrame({"id": [4], "Name": ["w"]}).to_arrow(), mode="append")
    deltalake.write_deltalake(b, pl.DataFrame({"name": ["x"], "ID": [1]}).to_arrow())
    deltalake.write_deltalake(c, pl.DataFrame({"id": ["1"], "Name": ["x"]}).to_arrow())
    ha, hb, hc = (maintenance.health(p, local=True) for p in (a, b, c))
    assert (ha["rows"], ha["columns"], hb["rows"]) == (4, 2, 1)
    assert ha["schema_fp"] == hb["schema_fp"] != hc["schema_fp"]


def test_a_shortcut_reads_its_targets_log_so_it_isnt_a_copy():
    target = _t("bronze") | {"version": 7}
    shortcut = _t("silver") | {"version": 7}  # same version, bytes, files and last write: the same log
    assert _dups(target, shortcut) == []
    # a real second load beside the shortcut still is
    (o,) = _dups(target, shortcut, _t("gold") | {"version": 3})
    assert [a["item_id"] for a in o["artifacts"]] == ["bronze", "gold"]
    # without a version the tables can't be told to be one log, so they're kept apart
    assert len(_dups(_t("bronze") | {"version": None}, _t("silver") | {"version": None})) == 1
