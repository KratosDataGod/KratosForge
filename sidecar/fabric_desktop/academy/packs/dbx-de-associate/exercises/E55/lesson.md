# Liquid clustering and predictive optimization

Three tables need a new layout. orders is partitioned by order_date and Z-ordered by customer_id, with nightly OPTIMIZE and weekly VACUUM jobs; events has no layout at all and its queries keep changing; inventory_snapshots is an external table. The account has predictive optimization enabled, but during a migration someone turned it off for the main catalog. Plan the layout and the maintenance.

## What you'll do

Understand the features of Liquid Clustering and predictive optimization.

## Liquid clustering

Liquid clustering lays out a table's data by its clustering keys, so queries that filter on those keys skip most files. It replaces partitioning and `ZORDER`, and can't be combined with either.

```sql
CREATE TABLE main.sales.orders_v2 (order_id BIGINT, order_date DATE, customer_id BIGINT, amount DECIMAL(12,2))
CLUSTER BY (order_date, customer_id);

ALTER TABLE legacy.ops.inventory_snapshots CLUSTER BY (snapshot_date, warehouse_id);
ALTER TABLE main.web.events CLUSTER BY AUTO;
OPTIMIZE legacy.ops.inventory_snapshots;        -- clusters new data, incrementally
OPTIMIZE legacy.ops.inventory_snapshots FULL;   -- reclusters everything, after first enabling or changing keys
```

- Up to four clustering keys. Pick the columns queries filter on most.
- Change keys any time with `ALTER TABLE ... CLUSTER BY (...)`; existing data isn't rewritten. `CLUSTER BY NONE` turns it off.
- Coming from partitioning and Z-order, use both the partition columns and the `ZORDER BY` columns as keys. On Databricks Runtime 18.1 and above, `ALTER TABLE ... REPLACE PARTITIONED BY WITH CLUSTER BY (...)` converts a partitioned table.
- `CLUSTER BY AUTO` (automatic liquid clustering) lets Databricks pick keys from the query workload. It needs predictive optimization.

## Predictive optimization

Predictive optimization runs `OPTIMIZE`, `VACUUM` and `ANALYZE` on Unity Catalog managed tables when it judges them worth running. It's enabled by default. It doesn't run on external tables, and its `OPTIMIZE` never runs `ZORDER`. When it's on, Databricks recommends turning off scheduled `OPTIMIZE` jobs.

Accounts, catalogs, schemas and tables inherit the setting from above, and each level can override it:

```sql
ALTER CATALOG main INHERIT PREDICTIVE OPTIMIZATION;
ALTER SCHEMA main.web ENABLE PREDICTIVE OPTIMIZATION;
DESCRIBE CATALOG EXTENDED main;
```

## What this run proves

- Your layout and maintenance plan replaces partitioning and Z-order with liquid clustering keys, uses automatic clustering only where predictive optimization can run, turns predictive optimization back on for the catalog, and keeps scheduled OPTIMIZE only for the external table, as the Databricks docs on liquid clustering and predictive optimization describe, checked against a model on this PC.

## What it doesn't prove

- Running CLUSTER BY, OPTIMIZE or ALTER CATALOG: no Delta table or Unity Catalog runs here.
- How long reclustering takes, which keys automatic clustering would pick, or what predictive optimization costs.
