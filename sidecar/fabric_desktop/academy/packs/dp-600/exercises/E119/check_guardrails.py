# E119: will this Direct Lake model stay within the guardrails on F64? Run it with Run, check with Check my work.
# table_stats.csv is a seeded copy of the Delta tables' statistics (what DESCRIBE DETAIL and the Parquet footers would
# tell you). GUARDRAILS is the Direct Lake overview's table for three SKUs; None means unlimited.
import json  # noqa: F401 - you write out/verdict.json with it
import os

import polars as pl

stats = pl.read_csv("table_stats.csv")
GUARDRAILS = {
    "F32": {"parquet_files": 1000, "row_groups": 1000, "rows": 300_000_000, "model_size_gb": 40},
    "F64": {"parquet_files": 5000, "row_groups": 5000, "rows": 1_500_000_000, "model_size_gb": None},
    "F128": {"parquet_files": 5000, "row_groups": 5000, "rows": 3_000_000_000, "model_size_gb": None},
}
FIXES = ("optimize", "more_capacity_or_fewer_rows")

# Your work:
# 1. For each SKU, list the tables that exceed a per-table guardrail (a value above the limit; equal is within it),
#    and whether the model's total size exceeds its model size guardrail.
# 2. For each table over on F64, pick a fix from FIXES: optimize when only files or row groups are over (compaction
#    fixes those), more_capacity_or_fewer_rows when its row count is over.
# 3. Say what happens on F64 for each setup: on_sql_automatic and on_sql_directlakeonly are direct_lake, directquery
#    or error; on_onelake is falls_back, refresh_fails or nothing_happens.
# 4. Write out/guardrails.parquet (table, over_f64, reasons: a comma-separated list or empty) and out/verdict.json:
#    {"over_on": {sku: [tables]}, "model_size_over": {sku: bool}, "fix": {table: fix},
#     "on_sql_automatic": ..., "on_sql_directlakeonly": ..., "on_onelake": ...}
os.makedirs("out", exist_ok=True)
