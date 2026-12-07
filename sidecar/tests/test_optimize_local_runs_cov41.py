"""optimize/local_runs.py (cov41): a row whose time can't be read is left out, never guessed."""

from __future__ import annotations

from fabric_desktop.optimize import local_runs

URI = "abfss://ws1@onelake.dfs.fabric.microsoft.com/lh1/Tables/dbo/orders"


def _write(finished):
    return {"job": "Notebook write", "table_uri": URI, "finished_at": finished, "seconds": 3, "rows": 10}


def test_a_write_with_a_time_that_isnt_one_is_left_out():
    rows = local_runs.from_history([_write("not a time"), _write("2026-12-01T10:00:00Z")], "inst")
    assert len(rows) == 1 and rows[0]["finished_at"].startswith("2026-12-01")


def test_a_scheduled_run_with_an_unreadable_start_waits_like_one_still_going():
    run = {"label": "nb", "schedule_id": "s1", "started": "yesterday", "ended": "2026-12-01T10:00:00Z", "status": "ok"}
    assert local_runs.from_schedule_runs([run], {"nb"}, "inst") == []
