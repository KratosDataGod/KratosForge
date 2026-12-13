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

# Your work: the reference solution.
os.makedirs("out", exist_ok=True)
CHECKS = (("parquet_files", "parquet_files"), ("row_groups", "row_groups"), ("rows", "rows"))


def reasons(row, limits):
    return [name for name, col in CHECKS if row[col] > limits[name]]


rows = list(stats.iter_rows(named=True))
over_on = {sku: [r["table"] for r in rows if reasons(r, lim)] for sku in GUARDRAILS for lim in [GUARDRAILS["F64"]]}
total_gb = sum(r["size_gb"] for r in rows)
model_size_over = {sku: lim["model_size_gb"] is not None and total_gb > lim["model_size_gb"] for sku, lim in GUARDRAILS.items()}
fix = {}
for r in rows:
    why = reasons(r, GUARDRAILS["F64"])
    if why:
        fix[r["table"]] = "more_capacity_or_fewer_rows" if "rows" in why else "optimize"
table = pl.DataFrame([{"table": r["table"], "over_f64": bool(reasons(r, GUARDRAILS["F64"])),
                       "reasons": ",".join(reasons(r, GUARDRAILS["F64"]))} for r in rows])
table.write_parquet("out/guardrails.parquet")
verdict = {"over_on": over_on, "model_size_over": model_size_over, "fix": fix,
           "on_sql_automatic": "directquery", "on_sql_directlakeonly": "error", "on_onelake": "refresh_fails"}
with open("out/verdict.json", "w", encoding="utf-8") as f:
    json.dump(verdict, f, indent=2)
print(f"over on F64: {over_on['F64']}")
