# Incremental batch load with a watermark

**Why not reload everything.** A full reload reads every source row on every run, so it gets slower as
the source grows. If the source only keeps recent changes, a full reload also drops older rows that
the target should keep.

**The watermark.** An incremental load saves where it got to, usually the latest change time it
loaded, in a small table. The next run reads only the rows changed after that time.

- Use *after* (`>`), not *at or after*. The row at the watermark was loaded last time.
- Compare the full timestamp. A filter on the date alone skips the rest of the watermark's day.
- Move the watermark only to what you actually loaded, and only after the write worked. When
  nothing new arrived, leave it as it is.

**One change per key.** An order can change several times between runs. Keep its latest change, for
example with `row_number()` over a window partitioned by the key and ordered by the change time,
newest first. Delta refuses a MERGE when several source rows match the same target row.

**MERGE by key.** `DeltaTable.forName(spark, "silver.orders").alias("t").merge(src.alias("s"),
"t.order_id = s.order_id")` with `whenMatchedUpdateAll()` and `whenNotMatchedInsertAll()` updates
the orders silver has and inserts new ones. Rows the batch doesn't mention stay as they are.

**Rerun safety.** A job that fails halfway, or is started twice, must not double rows. With a MERGE by
key and a watermark that only moves forward, a second run reads nothing new and changes nothing.

On this PC, `spark` is DuckDB's PySpark-compatible API, not Apache Spark, and `DeltaTable.merge` runs
on delta-rs. Your code is checked on the exercise data, again on rows you haven't seen, and by running
it a second time.
