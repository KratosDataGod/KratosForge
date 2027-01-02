# E111: read a Performance Analyzer recording and pick a fix for each slow visual. Run it with Run, check with
# Check my work. perf_runs.csv is a simplified copy of three recordings of one report page (Refresh visuals pressed
# three times): one row per run, visual and step, with the milliseconds Performance Analyzer showed.
import json  # noqa: F401 - you write out/findings.json with it
import os

import polars as pl

runs = pl.read_csv("perf_runs.csv")
STEPS = {"DAX query": "dax_query_ms", "Visual display": "visual_display_ms", "Other": "other_ms"}
FIXES = ("tune_dax", "simplify_visual", "fewer_visuals", "none")
SLOW_MS = 1000   # the team only acts on visuals whose average total is at least this

# Your work: the reference solution.
os.makedirs("out", exist_ok=True)
wide = (runs.filter(pl.col("run") == 1).with_columns(pl.col("step").replace_strict(STEPS).alias("step"))
        .group_by("visual_id", "step").agg(pl.col("ms").mean().round(0).cast(pl.Int64))
        .pivot(on="step", index="visual_id", values="ms")
        .with_columns(total_ms=pl.col("dax_query_ms") + pl.col("visual_display_ms") + pl.col("other_ms")))
FIX_FOR = {"dax_query": "tune_dax", "visual_display": "simplify_visual", "other": "fewer_visuals"}
rows = []
for r in wide.sort("visual_id").iter_rows(named=True):
    steps = {"dax_query": r["dax_query_ms"], "visual_display": r["visual_display_ms"], "other": r["other_ms"]}
    biggest = max(steps, key=steps.get)
    fix = FIX_FOR[biggest] if r["total_ms"] >= SLOW_MS else "none"
    rows.append({**r, "biggest": biggest, "fix": fix})
table = pl.DataFrame(rows)
table.write_parquet("out/visual_times.parquet")
findings = {"visuals": {r["visual_id"]: {k: v for k, v in r.items() if k != "visual_id"} for r in rows},
            "slowest": max(rows, key=lambda r: r["total_ms"])["visual_id"]}
with open("out/findings.json", "w", encoding="utf-8") as f:
    json.dump(findings, f, indent=2)
print(f"{len(rows)} visuals; slowest {findings['slowest']}")
