"""More mutation kill tests for Compare data on the SQL page (batch 649): the limits at their values, the offset
refused by this module itself, the compare's time and keys as the page shows them, and the export's folder and
note. A fake ``runs`` hands back small pyarrow tables; nothing runs a query."""

from __future__ import annotations

import pyarrow as pa
import pytest

from fabric_desktop import csv_cells, sql_compare, verify
from test_sql_compare_mutation import A, B, runs_of  # noqa: E402 - the first mutation tests' tables
from tests.module_time import own_time


def test_the_limits_have_their_documented_values():
    assert (sql_compare.PAGE_ROWS, sql_compare.MAX_KEYS, sql_compare.MAX_TOLERANCES) == (50, 8, 50)
    assert sql_compare._rules(None, None)["examples"] == 50


@pytest.mark.parametrize("offset", [-1, True, 1.0, "1", None])
def test_an_offset_that_isnt_a_whole_number_0_or_more_is_refused_here(offset):
    with pytest.raises(ValueError, match="^offset is a whole number of rows to skip, 0 or more, not "):
        sql_compare._offset(offset)


@pytest.mark.parametrize("offset", [0, 7])
def test_a_whole_number_offset_is_kept(offset):
    assert sql_compare._offset(offset) == offset


def test_the_compare_says_how_long_it_took_to_the_hundredth(monkeypatch):
    ticks = iter([100.0, 100.1234])
    monkeypatch.setattr(own_time(monkeypatch, sql_compare), "monotonic", lambda: next(ticks))
    assert sql_compare.compare(runs_of(A, B), "a", "b", keys=["id"])["seconds"] == 0.12


def test_the_keys_are_given_back_and_none_is_an_empty_list():
    assert sql_compare.compare(runs_of(A, B), "a", "b", keys=["id"])["keys"] == ["id"]
    assert sql_compare.compare(runs_of(A, B), "a", "b")["keys"] == []


def test_a_checksum_only_compare_starts_at_row_0():
    out = sql_compare._shape(verify.compare(pa.table(A), pa.table(B), {"limit_rows": 2}), pa.table(A), pa.table(B),
                             {}, {}, None, 0.0)
    assert out["counts"] is None and out["offset"] == 0


def test_the_export_makes_its_folder_and_any_folder_above_it(tmp_path):
    folder = tmp_path / "home" / "Downloads"
    out = sql_compare.export(runs_of(A, B, folder), "a", "b", keys=["id"], name="t")
    assert out["rows"] == 4 and folder.is_dir()


def test_a_protected_cell_is_noted_without_offering_raw_values(tmp_path):
    a = {"id": [1], "s": ["=1+1"]}
    b = {"id": [1], "s": ["x"]}
    out = sql_compare.export(runs_of(a, b, tmp_path), "a", "b", keys=["id"])
    assert out["notes"] == [csv_cells.note(1, can_keep_raw=False)]
    assert out["notes"] != [csv_cells.note(1, can_keep_raw=True)]
