"""Mutation batch 681: Snowflake credits of tagged queries. The published rates by size, rounding,
odd figures and times, the request the read sends, the error cut, the period, and the per-account
file. Against fakes only; no live account."""

from __future__ import annotations

import datetime as dt
import json

import pyarrow as pa
import pytest

from fabric_desktop.engines import snowflake_query_credits as sqc
from fabric_desktop.engines.contract import CellResult

CONN = {"platform": "snowflake", "account": "myorg-acct"}


def _table(**cols):
    base = {"QUERY_ID": ["q"], "QUERY_TAG": ["kf:x"], "WAREHOUSE_NAME": ["WH"], "WAREHOUSE_SIZE": ["X-Small"],
            "WAREHOUSE_TYPE": ["STANDARD"], "START_TIME": [None], "EXECUTION_TIME": [3600000], "BYTES_SCANNED": [1]}
    return pa.table(base | cols)


def _row(**cols):
    [row] = sqc.rows_from(_table(**cols))
    return row


@pytest.mark.parametrize("size, rate", [
    ("X-Small", 1), ("Small", 2), ("Medium", 4), ("Large", 8), ("X-Large", 16), ("2X-Large", 32),
    ("3X-Large", 64), ("4X-Large", 128), ("5X-Large", 256), ("6X-Large", 512)])
def test_each_size_uses_its_published_rate(size, rate):
    assert sqc.credits(size, "STANDARD", 3600) == (float(rate), float(rate), "")


def test_an_unknown_size_or_a_missing_run_time_has_its_reason():
    assert sqc.credits("Huge", "STANDARD", 60) == (None, None, "The credit rate of a Huge warehouse isn't known here.")
    assert sqc.credits("X-Small", "STANDARD", None) == (None, None, "Its run time wasn't recorded.")
    row = _row(EXECUTION_TIME=[None], WAREHOUSE_SIZE=["Huge"])
    assert row["seconds"] is None and row["credits"] is None and row["reason"] == "Its run time wasn't recorded."
    row = _row(WAREHOUSE_SIZE=["Huge"])
    assert row["credits"] is None and row["credits_per_hour"] is None and "Huge" in row["reason"]


def test_credits_round_to_six_places_and_seconds_to_three():
    assert _row(EXECUTION_TIME=[1])["credits"] == 0.0            # 0.001 s at 1 credit an hour
    assert _row(EXECUTION_TIME=[0.4])["seconds"] == 0.0          # 0.0004 s
    assert _row(EXECUTION_TIME=[1234])["seconds"] == 1.234


@pytest.mark.parametrize("value, kept", [(0, 0.0), (0.5, 0.5), (-1, None), (float("inf"), None), ("x", None)])
def test_bytes_scanned_keeps_zero_and_fractions_and_drops_negative_or_endless(value, kept):
    assert _row(BYTES_SCANNED=pa.array([value] if not isinstance(value, str) else [value]))["bytes_scanned"] == kept


def test_start_time_is_utc_text_from_an_aware_or_naive_time_or_as_given():
    two = dt.timezone(dt.timedelta(hours=2))
    assert _row(START_TIME=[dt.datetime(2026, 11, 23, 9, tzinfo=two)])["start"] == "2026-11-23T07:00:00Z"
    assert sqc._when(dt.datetime(2026, 11, 23, 9)) == "2026-11-23T09:00:00Z"
    assert sqc._when("2026-11-23 09:00") == "2026-11-23 09:00"
    assert sqc._when("") is None and sqc._when(None) is None


def test_a_seven_day_read_and_twenty_tags_are_allowed():
    sql = sqc.query(7, [f"t{i}" for i in range(20)])
    assert "DATEADD(day, -7," in sql and "'t19'" in sql
    assert sql.endswith("LIMIT 500")


class _Session:
    def __init__(self, seen, result):
        self.seen, self.result = seen, result

    def execute(self, request):
        self.seen.append(request)
        return self.result

    def close(self):
        pass


class _Adapter:
    def __init__(self, result):
        self.seen, self.result = [], result

    def open_session(self, config, authorization=None):
        return _Session(self.seen, self.result)


def test_the_read_asks_for_500_rows_and_no_preview():
    adapter = _Adapter(CellResult("ok", [], 1.26, 1, "snowflake-sql", _table()))
    out = sqc.read(adapter, CONN, "WH", 30, ["kf:x"], object())
    [request] = adapter.seen
    assert request.preview_rows == 0 and request.result_rows == 500
    assert out["seconds"] == 1.3


def test_the_period_ends_now_and_starts_the_given_days_before():
    out = sqc.read(_Adapter(CellResult("ok", [], 1.0, 1, "snowflake-sql", _table())), CONN, "WH", 7, ["kf:x"], object())
    start = dt.datetime.strptime(out["period"]["start"], "%Y-%m-%dT%H:%M:%SZ")
    end = dt.datetime.strptime(out["period"]["end"], "%Y-%m-%dT%H:%M:%SZ")
    assert end - start == dt.timedelta(days=7) and out["period"]["end"] == out["read_at"]


def test_a_long_error_is_cut_to_600_characters():
    result = CellResult("error", [{"type": "error", "evalue": "e" * 700}], 1.0, None, "snowflake-sql")
    out = sqc.read(_Adapter(result), CONN, "WH", 30, ["kf:x"], object())
    assert out == {"ok": False, "error": "e" * 599 + "…"}


def test_the_account_file_name_keeps_letters_and_digits_and_80_of_them(tmp_path):
    p = sqc._file(tmp_path, "my.org-1")
    assert p.name.startswith("account-my_org_1-") and len(p.stem.rsplit("-", 1)[1]) == 12
    long = sqc._file(tmp_path, "a" * 100)
    assert long.name.startswith("account-" + "a" * 80 + "-") and long.name.endswith(".json")
    assert len(long.name) == len("account-") + 80 + 1 + 12 + len(".json")


def test_save_makes_the_folders_and_saves_again_over_them(tmp_path):
    root = tmp_path / "deep" / "sf"
    result = {"ok": True, "schema": sqc.SCHEMA, "queries": []}
    sqc.save(root, "acct", result)
    sqc.save(root, "acct", result | {"days": 7})
    assert sqc.last(root, "acct")["days"] == 7
    assert json.loads(sqc._file(root, "acct").read_text(encoding="utf-8"))["account"] == "acct"
