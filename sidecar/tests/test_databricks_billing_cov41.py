"""engines/databricks_billing.py (cov41): a run row's DBU that isn't a number is dropped, and a start time
the warehouse gives as text is kept as written."""

from __future__ import annotations

import pyarrow as pa

from fabric_desktop.engines import databricks_billing as bill


def test_a_dbu_that_isnt_a_number_drops_the_row_and_a_text_start_is_kept():
    table = pa.table({"job_id": ["1", "1", "1"], "job_run_id": ["r1", "r2", "r3"], "sku_name": ["JOBS", "JOBS", "JOBS"],
                      "started": ["2026-11-23T09:00:00Z", "2026-11-23T10:00:00Z", None], "dbu": ["1.5", "lots", None]})
    rows = bill.run_rows_from(table)
    assert rows == [{"job_id": "1", "job_run_id": "r1", "sku": "JOBS", "started": "2026-11-23T09:00:00Z", "dbu": 1.5}]


def test_no_table_gives_no_rows():
    assert bill.run_rows_from(None) == []
