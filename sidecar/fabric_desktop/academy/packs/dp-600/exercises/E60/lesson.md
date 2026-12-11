# PySpark joins: broadcast a small dimension

Sales land in silver.sales, and silver.dim_store keeps every region a store has belonged to, with is_current on the latest. The regional report needs gold.sales_by_region: sales and number of sales per current region, with sales from stores not yet in the dimension under Unknown.

## What you'll do

Join a large fact table to a small dimension in PySpark with a broadcast hint, keep only the dimension's current rows, keep facts whose key the dimension doesn't know, and write a summary table that a rerun replaces.

## Background

When one side of a join is small, Spark can send a copy of it to every executor (a broadcast join) instead of shuffling both sides by the key. `F.broadcast(df)` asks for it; Spark also does it on its own below `spark.sql.autoBroadcastJoinThreshold`. Broadcast the small side, never the large one.

A dimension that keeps history (a type 2 dimension) has several rows per key; join only the current ones, or each sale is counted once per version of its store. A left join keeps sales whose store isn't in the dimension yet; an inner join silently drops them.

The PySpark API here runs on DuckDB, which has no executors: `F.broadcast` is accepted and changes nothing, so the grading reads only your table.

## Steps

1. Read silver.dim_store and keep its current rows (store_id and region).
2. Left join silver.sales to them with F.broadcast on the stores, and put sales with no store under region Unknown.
3. Group by region into sales (sum of amount) and sale_count, and overwrite gold.sales_by_region.

## What this run proves

- Your PySpark code ran on DuckDB's PySpark API on this PC and built the right summary on the exercise's data and on data you haven't seen, and a rerun leaves it the same.

## What it doesn't prove

- That the join was broadcast: DuckDB has no executors or query plans, so F.broadcast is accepted and has no effect.
- Spark's join strategies, the broadcast threshold or performance on a Fabric Spark pool.

## Microsoft Learn

- [Apache Spark runtime in Fabric](https://learn.microsoft.com/fabric/data-engineering/runtime)
- [Develop, execute and manage notebooks](https://learn.microsoft.com/fabric/data-engineering/author-execute-notebook)
- [Slowly changing dimension type 2](https://learn.microsoft.com/fabric/data-factory/slowly-changing-dimension-type-two)
