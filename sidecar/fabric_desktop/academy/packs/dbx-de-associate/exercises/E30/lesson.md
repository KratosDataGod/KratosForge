# Expectations that warn, drop and fail, and their metrics

The data team has written four rules for orders_silver in the orders pipeline. Some rows should be kept and counted, some removed, and one kind of bad row means tonight's export is broken and nothing should be loaded. Write the expectations, then predict what tonight's update will report, and what would happen if one order_id were NULL.

## What you'll do

Apply data quality checks and validation rules to ensure reliable Silver and Gold datasets.

## Three actions

| Action | SQL | Python | What happens to a bad row | Metrics |
| --- | --- | --- | --- | --- |
| warn (default) | `EXPECT (...)` | `@dp.expect` | Written to the target | Recorded |
| drop | `EXPECT (...) ON VIOLATION DROP ROW` | `@dp.expect_or_drop` | Dropped before the write | The count dropped is logged |
| fail | `EXPECT (...) ON VIOLATION FAIL UPDATE` | `@dp.expect_or_fail` | The update fails and is rolled back | Not recorded |

```sql
CREATE OR REFRESH STREAMING TABLE orders_silver (
  CONSTRAINT valid_order_id EXPECT (order_id IS NOT NULL) ON VIOLATION FAIL UPDATE,
  CONSTRAINT positive_amount EXPECT (amount > 0) ON VIOLATION DROP ROW
)
AS SELECT * FROM STREAM(orders_bronze);
```

```python
from pyspark import pipelines as dp

@dp.table()
@dp.expect_or_fail("valid_order_id", "order_id IS NOT NULL")
@dp.expect_or_drop("positive_amount", "amount > 0")
@dp.expect("has_email", "email IS NOT NULL")
def orders_silver():
    return spark.readStream.table("orders_bronze")
```

`@dp.expect_all`, `@dp.expect_all_or_drop` and `@dp.expect_all_or_fail` take a dictionary of several rules. An expectation's name must be unique for its dataset.

## Where the metrics are

In the pipeline UI, open the pipeline's Tables tab and click View data quality: it shows the share of records written and dropped, and each expectation's action, failure rate and failed records. The same numbers are in the pipeline's event log.

## The data team's rules for orders_silver

- valid_order_id, `order_id IS NOT NULL`: a NULL order_id means the export is broken. Stop the update.
- positive_amount, `amount > 0`: remove bad rows from silver, and count them.
- known_currency, `currency IN ('EUR', 'USD', 'GBP')`: remove bad rows from silver, and count them.
- has_email, `email IS NOT NULL`: keep the row; marketing only wants to know how many lack an email.

## What this run proves

- Your expectations give each data quality rule the action asked for, warn, drop or fail, and your prediction of the update's rows written, rows dropped and failed records follows from those actions, as the Databricks expectations docs describe, checked against a model on this PC.

## What it doesn't prove

- That a pipeline runs these expectations and reports these numbers: no pipeline runs here. The batch is described by counts, not real rows.
- Reading the metrics in the pipeline UI or the event log, or quarantining bad rows to a separate table (E31 practises that in PySpark).
