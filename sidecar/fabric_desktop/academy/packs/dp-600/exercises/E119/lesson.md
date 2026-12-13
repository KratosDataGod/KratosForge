# Guardrails: will this model fall back on F64?

Ridgeway Logistics plans to move its sales model to Direct Lake on an F64 capacity. An engineer exported the lakehouse's table statistics: one fact table has grown past a billion rows and two were loaded in thousands of small files. Before the move, the architect wants to know which tables would break the guardrails, whether compaction or a bigger capacity fixes each one, and what users would see.

## What you'll do

Check a Direct Lake model's Delta tables against the capacity guardrails, find which tables exceed them on F32, F64 and F128, pick the fix for each, and say what happens to queries on F64 under each fallback setting and on Direct Lake on OneLake.

## How it runs here

Your script runs on this PC with Python, Polars and DuckDB, on seeded data in the exercise folder. Check my work reads the files it writes. Nothing connects to a service.

## Notes

- **Guardrails** (Direct Lake overview) cap, per table, the number of Parquet files, row groups and rows, and on smaller SKUs the model's size on disk or in OneLake. F32: 1,000 files, 1,000 row groups, 300 million rows, 40 GB. F64: 5,000, 5,000, 1,500 million, no size limit. F128: 5,000, 5,000, 3,000 million, no size limit.
- **Fixes.** Optimizing (compacting) a table reduces its files and row groups; a capacity with a higher row limit, or fewer rows, is the only fix for the row guardrail.
- **Direct Lake on SQL** falls back to DirectQuery when a guardrail is exceeded under the default Automatic behaviour; with DirectLakeOnly the query fails instead.
- **Direct Lake on OneLake** never falls back: when a guardrail is exceeded, refresh fails and the model can't be queried until the tables are back within the guardrails.

## Common mistakes

- Treating a value equal to the limit as over it.
- Buying a bigger capacity for a small-files problem: F128 keeps the same file and row group limits.
- Expecting a Direct Lake on OneLake model to fall back the way a SQL one does.

## What this run proves

- Your script ran on this PC, compared each table's statistics with the guardrails for F32, F64 and F128, and wrote the right tables over, model size verdicts, fixes and F64 outcomes.

## What it doesn't prove

- That a model fell back or a refresh failed: nothing connects to Fabric. A learner-started check on a real capacity would add that later.
- Max memory and column paging, which affect performance rather than fallback.
- Statistics read from real Delta tables: table_stats.csv is seeded.

## Sources

- [Direct Lake overview](https://learn.microsoft.com/fabric/fundamentals/direct-lake-overview)
- [How Direct Lake works](https://learn.microsoft.com/fabric/fundamentals/direct-lake-how-it-works)
