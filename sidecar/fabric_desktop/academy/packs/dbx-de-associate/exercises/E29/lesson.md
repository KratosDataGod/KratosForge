# A declarative pipeline: bronze, silver and gold datasets

JSON order files land in /Volumes/main/landing/orders/ once a night. The team is replacing three notebooks with one pipeline that writes to main.sales: bronze keeps every file's rows, silver cleans them and must never hold a row with no order_id (the data team wants those dropped and counted), and gold totals revenue per day for a dashboard. A first draft of the pipeline settings has no dataset types yet and runs continuously.

## What you'll do

Build bronze, silver and gold datasets in a declarative pipeline, with streaming tables, a materialized view and a data quality expectation.

## A pipeline in SQL

The same pipeline as a SQL source file:

```sql
CREATE OR REFRESH STREAMING TABLE orders_bronze
AS SELECT *
FROM STREAM read_files('/Volumes/main/landing/orders/', format => 'json');

CREATE OR REFRESH STREAMING TABLE orders_silver (
  CONSTRAINT valid_order_id EXPECT (order_id IS NOT NULL) ON VIOLATION DROP ROW
)
AS SELECT order_id, customer_id, CAST(amount AS DECIMAL(12,2)) AS amount, CAST(order_ts AS TIMESTAMP) AS order_ts
FROM STREAM(orders_bronze);

CREATE OR REFRESH MATERIALIZED VIEW daily_revenue
AS SELECT date(order_ts) AS order_date, sum(amount) AS revenue
FROM orders_silver
GROUP BY date(order_ts);
```

## And in Python

```python
from pyspark import pipelines as dp
from pyspark.sql import functions as F

@dp.table()
def orders_bronze():
    return spark.readStream.format("cloudFiles").option("cloudFiles.format", "json").load("/Volumes/main/landing/orders/")

@dp.table()
@dp.expect_or_drop("valid_order_id", "order_id IS NOT NULL")
def orders_silver():
    return spark.readStream.table("orders_bronze").select("order_id", "customer_id", "amount", "order_ts")

@dp.materialized_view()
def daily_revenue():
    return (spark.read.table("orders_silver")
            .groupBy(F.to_date("order_ts").alias("order_date"))
            .agg(F.sum("amount").alias("revenue")))
```

`@dp.table` with a streaming DataFrame is a streaming table; `@dp.materialized_view` is a materialized view; `@dp.temporary_view` is a view that exists only inside the pipeline.

## Choosing the dataset type

- **Streaming table**: each record processed once from an append-only source. Ingestion, and incremental processing of growing data.
- **Materialized view**: recomputed as needed to reflect the current state of its sources. Aggregations, joins, and results read by many consumers.
- **View**: evaluated on demand, not persisted, only usable inside the pipeline.

A pipeline runs **triggered** (process what's new, then stop) or **continuous** (keep running for low latency).

## What this run proves

- Your pipeline model ingests files into a bronze streaming table, cleans them into a silver streaming table with an expectation that drops rows with no order_id, aggregates them in a gold materialized view, and runs as a triggered pipeline, as the Databricks pipeline docs describe, checked against a model on this PC.

## What it doesn't prove

- That the pipeline's SQL or Python runs: no pipeline runs here, and the queries in the document are only shown, not checked.
- Auto Loader options, schema evolution, the event log, or full refreshes.
