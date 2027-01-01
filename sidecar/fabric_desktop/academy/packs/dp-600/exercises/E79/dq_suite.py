# E79: reconcile silver_sales.csv with the source. Write out/dq_report.json with:
#   row_count, row_count_matches (against control.json), amount_total, amount_matches,
#   duplicate_ids, missing_ids (in source_sales.csv, not in silver), empty_customer_ids  (lists, sorted)
#   passed: true only if the counts and totals match and every list is empty
import json
import os
import polars as pl
