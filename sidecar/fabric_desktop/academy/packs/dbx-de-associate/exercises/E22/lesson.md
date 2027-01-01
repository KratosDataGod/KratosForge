# Broadcast joins: the hint, the threshold and the plan

The nightly_sales notebook joins 820 GB of orders with three dimension tables, and the shuffles take most of its run time. Someone added a BROADCAST hint to the customers join to speed it up, and since then the job fails now and then with executor memory errors. The team's rule: leave the session-wide threshold at its default and hint only the joins that need it. Decide how each join should run and predict what the plan will show.

## What you'll do

Combine DataFrames with a broadcast join: use the size threshold and the BROADCAST hint, keep large tables out of broadcasts, and read the join strategy in the plan.

## Broadcast joins

A join usually shuffles both tables so rows with the same key meet in the same task. A broadcast join copies the small table to every executor instead, so the big table never moves.

- **Automatically**: Spark broadcasts a table smaller than `spark.sql.autoBroadcastJoinThreshold`. The default is 10485760 bytes (10 MB). `-1` turns automatic broadcasting off.
- **With a hint**: `BROADCAST` (also spelled `BROADCASTJOIN` or `MAPJOIN`) on a table prioritizes broadcasting it even when its statistics are above the threshold. Spark doesn't promise to follow a hint when the strategy doesn't support the join type.
- **At run time on Databricks**: adaptive query execution switches a sort merge join to a broadcast hash join when a side's measured size is under `spark.databricks.adaptive.autoBroadcastJoinThreshold` (30MB by default).

```sql
SELECT /*+ BROADCAST(p) */ o.order_id, p.category
FROM silver.orders AS o
JOIN silver.products AS p ON o.product_id = p.product_id;
```

```python
from pyspark.sql.functions import broadcast
orders.join(broadcast(products), "product_id")
```

## Reading the plan

Run `EXPLAIN` before the query (or `df.explain()`): a broadcast equi-join shows `BroadcastHashJoin` with a `BroadcastExchange` under it; a shuffled one shows `SortMergeJoin` with an `Exchange` on each side.

## The settings document

`settings.json` lists the notebook's three joins with their sizes. For each one set `hint` (the text inside `/*+ ... */`, or `null`) and `expected_strategy`. Conf names are nested: `spark.sql.autoBroadcastJoinThreshold` is `spark` > `sql` > `autoBroadcastJoinThreshold`, in bytes.

## What this run proves

- Your settings broadcast the two small dimension tables, one through the size threshold and one through a BROADCAST hint, keep the 2.6 GB table out of a broadcast, and predict the join node each join shows in the physical plan, as the Spark and Databricks docs describe, checked against a model on this PC.

## What it doesn't prove

- That Spark picks these plans: no query runs here, and the sizes are given, not measured. Use EXPLAIN on Databricks to see the real plan.
- Adaptive query execution switching a sort merge join to a broadcast join at run time, which depends on the sizes measured while the query runs.
