# Reconcile the source and the target

**Green runs can still lose data.** A job that loads "everything after the newest day I have" works
while every day succeeds. When one day fails and the next succeeds, the newest day moves past the
failed one, and the job never looks back. Every run after that is green, and the gap stays.

**Reconcile.** Compare what the source has with what the target has:

- *Counts per batch.* Group both sides by the batch (here `batch_date`) and compare the counts. It
  shows which day is short, and it's the report finance trusts.
- *Rows by key.* A left anti join, `source.join(target.select("order_id"), "order_id", "left_anti")`,
  keeps the source rows the target doesn't have. It finds a missing day and a day that loaded only
  part of its rows.

**Recover safely.** Append only the rows the target is missing. Appending the whole extract doubles the
days you already have. Overwriting from the extract loses the days the extract no longer keeps, and
bronze is meant to keep the full history so you can reprocess and audit.

**Run it again.** After the fix, a second run finds nothing missing and changes nothing.

On this PC, `spark` is DuckDB's PySpark-compatible API, not Apache Spark. Your fix is checked on the
exercise data, again on rows you haven't seen, and by running it a second time.
