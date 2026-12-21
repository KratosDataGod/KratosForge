"""Mutation batch 700 (docs/quality/mutation/batch-700.md): saved cost settings take only the keys the
app knows, each metadata run's measurements name the run they came from, a run with no environment
says so when it is estimated from another environment's runs, a run of unknown time adds no seconds
to a report, and a price is kept to six decimals."""

from __future__ import annotations

import datetime as dt
import json

from fabric_desktop import costs
from fabric_desktop import measurement as ms

NOW = dt.datetime(2026, 10, 15, 12, tzinfo=dt.timezone.utc)
AT = "2026-10-15T10:00:00+00:00"


def test_a_saved_key_the_app_does_not_know_is_not_taken():
    out = costs.settings({"python_cu": 4, "made_up": 5, "price_per_cu_hour_old": 0.2})
    assert out["python_cu"] == 4.0
    assert set(out) == set(costs.DEFAULTS)


def test_each_metadata_run_measurement_names_its_run():
    runs = [{"entity": "orders", "run_id": "r1", "seconds": 30, "started_at": AT, "compute": "fabric"},
            {"entity": "orders", "run_id": "r2", "seconds": 30, "started_at": AT},
            {"entity": "orders", "run_id": "r3", "started_at": AT},
            {"entity": "orders", "run_id": "", "seconds": 30, "started_at": AT}]
    rows = costs.activities(runs, [], [], costs.settings(None))
    by_run = {r["fabric_job_cu"]["run_id"]: r for r in rows}
    assert set(by_run) == {"r1", "r2", "r3", None}  # an empty run id is no run id
    assert by_run["r2"]["scenario_cu"]["run_id"] == "r2"
    assert by_run["r3"]["scenario_cu"]["run_id"] == "r3"


def _fabric_and_local(local_env):
    runs = [{"entity": "orders", "env": "prod", "run_id": "f1", "seconds": 30, "started_at": AT,
             "compute": "fabric", "logic": "v1", "rows_read": 100},
            {"entity": "orders", "env": local_env, "run_id": "l1", "seconds": 10, "started_at": AT,
             "logic": "v1", "rows_read": 100}]
    return costs.activities(runs, [], [], costs.settings(None), now=NOW)


def test_a_run_with_no_environment_says_so_when_estimated_from_another():
    avoided = _fabric_and_local("")[1]["avoided_cu"]
    assert avoided["classification"] == ms.ESTIMATED
    assert "another environment (prod); this run was in no environment." in json.dumps(avoided)
    named = _fabric_and_local("dev")[1]["avoided_cu"]
    assert "another environment (prod); this run was in dev." in json.dumps(named)


def test_a_run_of_unknown_time_adds_no_seconds_to_the_report():
    rows = _fabric_and_local("prod")
    rows.append(dict(rows[1], seconds=None))
    rep = costs.report(rows, costs.settings(None), 7, now=NOW)
    assert rep["total"]["runs"] == 3
    assert rep["total"]["seconds"] == 40.0


def test_a_price_is_kept_to_six_decimals():
    # one CU-second at 0.1 per CU hour is 0.0000277...; six decimals give 0.000028
    cu = {"classification": ms.MEASURED, "value": 1.0, "unit": ms.CU_SECONDS}
    assert costs._money(cu, 0.1, "USD", "fabric_job_cost")["value"] == 0.000028
