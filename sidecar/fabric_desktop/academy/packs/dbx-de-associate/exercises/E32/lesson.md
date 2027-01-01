# Deduplicate after a retried job

**Why retries double rows.** A scheduler retries a job that failed or timed out. If the job had already
written its rows before it failed, an append writes them again. Nothing errors: the table just has two
copies of the batch.

**What the duplicates do to aggregates.**

- `count` and `sum` double for the affected rows.
- `avg` (or `mean`) can look right, because every row is doubled alike.
- `countDistinct` on the key gives the right count but leaves `sum` wrong. It hides the symptom; it
  doesn't fix the data.

**Deduplicate on the key.** `df.dropDuplicates(["payment_id"])` keeps one row per payment id.
`dropDuplicates()` with no columns only removes rows that are identical in every column. When the
copies differ (a load time, a run id), say which one wins, for example with `row_number()` over a
window partitioned by the key.

**Make the write safe to repeat.** Fixing the table once isn't enough if the next retry does it again.
Two common patterns:

- Rebuild: union what the table has with the new batch, deduplicate on the key and overwrite.
- MERGE on the key, inserting only rows the table doesn't have yet. On a large table this does less work.

Either way, running the job a second time gives the same table.

On this PC, `spark` is DuckDB's PySpark-compatible API, not Apache Spark. Your fix is checked on the
exercise data, again on rows you haven't seen, and by running it a second time, as a retry would.
