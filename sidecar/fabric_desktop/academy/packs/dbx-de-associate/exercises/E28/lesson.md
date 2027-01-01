# Gold for BI: view, table, materialized view or streaming table

The BI team has asked for five gold objects in main.gold. Each comes with a note on how it is used and how fresh it must be. Choose what kind of object each one should be and how it is kept up to date.

## What you'll do

Understand the difference between, and how to build, gold layer objects such as materialized views, views, streaming tables and tables for BI and analytics teams in Unity Catalog.

## Four kinds of gold object

| Object | Stores data? | Follows its sources? | Good for |
| --- | --- | --- | --- |
| View | No: runs its query on every read | Always current | Cheap queries, hiding columns, a consistent interface |
| Materialized view | Yes, precomputed | Recomputed on refresh, including updates, deletes and changed dimensions | Expensive aggregations and joins read often, dashboards |
| Streaming table | Yes | Processes each new row of an append-only source once | Ingestion and low-latency processing of growing data |
| Table | Yes | Only through your own INSERT, UPDATE, MERGE | Data you control, such as a frozen snapshot |

Materialized views and streaming tables are Unity Catalog managed tables backed by a pipeline. Joins in a streaming table don't recompute when a dimension changes; a materialized view's do.

## Creating them

```sql
CREATE VIEW main.gold.customer_contacts AS
SELECT customer_id, name, email, phone FROM main.silver.customers;

CREATE OR REPLACE MATERIALIZED VIEW main.gold.daily_sales_by_store
  SCHEDULE EVERY 1 HOUR
AS SELECT store_id, order_date, sum(amount) AS sales
FROM main.silver.orders GROUP BY store_id, order_date;

CREATE OR REFRESH STREAMING TABLE main.gold.pos_events_live
  TRIGGER ON UPDATE
AS SELECT * FROM STREAM(main.silver.pos_events);
```

`SCHEDULE EVERY n HOUR(S) | DAY(S) | WEEK(S)` or `SCHEDULE CRON` refreshes on the clock. `TRIGGER ON UPDATE` refreshes when a source table changes, at most once a minute unless you set `AT MOST EVERY`. You can also run `REFRESH MATERIALIZED VIEW` yourself or from a job.

## What this run proves

- Your choices give each BI need the gold object that fits it, a view, a table, a materialized view or a streaming table, with a refresh that matches the freshness asked for, as the Databricks docs on these objects describe, checked against a model on this PC.

## What it doesn't prove

- Creating or refreshing the objects: no SQL warehouse or pipeline runs here.
- Incremental refresh of materialized views, compute, cost, and privileges on the new objects.
