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

# Your work:
# 1. For each visual, average each step's milliseconds over the three runs (whole numbers), and add total_ms.
# 2. Name the step with the most time: biggest is dax_query, visual_display or other.
# 3. Pick a fix from FIXES for every visual: none when its total is under SLOW_MS, otherwise the fix for its
#    biggest step (see the lesson's notes on what each step measures).
# 4. Write out/visual_times.parquet (visual_id, dax_query_ms, visual_display_ms, other_ms, total_ms, biggest, fix)
#    and out/findings.json: {"visuals": {visual_id: {...the same fields...}}, "slowest": visual_id}
os.makedirs("out", exist_ok=True)
