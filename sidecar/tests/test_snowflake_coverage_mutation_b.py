"""snowflake_coverage.py paths that the batch 546 re-score showed no test pinned: a sample DuckDB stops with
a refusal by name, and which functions get the note on why they have no value check. Nothing here reads docs/."""

from __future__ import annotations

from types import SimpleNamespace

from fabric_desktop import snowflake_sql, snowflake_sql_parity
from fabric_desktop import snowflake_coverage as sc


def test_a_sample_duckdb_stops_by_name_is_refused_with_the_reason_after_the_error_type(monkeypatch):
    stop = "SFN-071 TIMESTAMP_TZ with another UTC offset: Runs only in Snowflake. Error: kept"
    monkeypatch.setattr(snowflake_sql, "translate", lambda sql: SimpleNamespace(
        runnable=True, duckdb_sql=f"SELECT error('{stop}')", statements=[SimpleNamespace(notes=[])]))
    status, note = sc._try("SELECT 1")
    assert status == "refused"
    assert note == stop


def test_only_a_function_not_checked_without_a_note_gets_the_reason_it_has_no_check(monkeypatch):
    monkeypatch.setattr(sc, "load", lambda: [{"name": n, "group": "Window"} for n in ("CUME_DIST", "NTILE", "RANDOM", "ABS")])
    monkeypatch.setattr(snowflake_sql_parity, "CASES", [])
    # RANDOM is the one listed in NOT_CHECKED (WR-329 gave the others value checks)
    answers = {"RANDOM": ("not checked", ""), "NTILE": ("runs", ""), "CUME_DIST": ("not checked", "its own note"),
               "ABS": ("not checked", "")}
    monkeypatch.setattr(sc, "check", lambda function, cases: answers[function["name"]])
    assert [(r["status"], r["note"]) for r in sc.coverage()] == [
        ("not checked", "its own note"), ("runs", ""), ("not checked", sc.NOT_CHECKED["RANDOM"]), ("not checked", "")]
