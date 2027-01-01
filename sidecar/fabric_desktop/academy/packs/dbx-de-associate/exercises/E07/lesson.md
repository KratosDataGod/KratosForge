# Streaming as scheduled runs: availableNow and checkpoints

**A stream doesn't have to run all day.** A Structured Streaming query reads a source incrementally.
With `trigger(availableNow=True)` it processes everything available when it starts, then stops. A job
can run it on a schedule: each run picks up where the last one stopped. Databricks recommends
`availableNow` for incremental batch work; `Trigger.Once` is deprecated. Without a trigger, a query
keeps running, starting each micro-batch as soon as the previous one ends.

**The checkpoint is the memory.** `option("checkpointLocation", ...)` names a folder where the query
records what it has processed: which table versions or which files. Run the query again with the same
folder and it starts after them. Rules:

- One checkpoint folder per query, the same on every run.
- A new folder means a new query: it starts from the beginning and reads everything again.
- Two queries never share a folder.

**A Delta table as a source.** `spark.readStream.table("bronze.clicks")` first takes the table as it
is, then the rows each new commit appends.

**Filters and NULL.** A filter keeps a row only when its condition is true. For a NULL `user_agent`,
`lower(user_agent).contains("bot")` is NULL, and so is its negation, so both drop the row. Test for
NULL yourself when NULL rows must stay.

On this PC, `spark` is DuckDB's PySpark-compatible API, not Apache Spark, and every stream runs as
availableNow in one batch. Your code is checked on the exercise data, again on rows you haven't seen,
and by running the whole script a second time.
