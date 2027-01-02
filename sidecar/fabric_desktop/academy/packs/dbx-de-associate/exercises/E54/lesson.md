# Broken: one task is 20 times slower; find the skewed key

Stage 14 of nightly_orders joins orders with customers on customer_id. 199 of its 200 tasks finish in about 20 seconds; one takes almost 7 minutes. A teammate's query blamed customer C-117004, and that turned out to be wrong. Fix the query.

## What you'll do

Identify data skew from task-level metrics, then trace it to the key that caused it.

## How skew happens

A join or aggregation shuffles rows so that every row with the same key lands in the same partition, and each partition is one task. If one key has far more rows than the others, its task does far more work. In the Spark UI you see it in the stage's Summary Metrics: the Max duration is far above the 75th percentile, and the task table shows one task reading much more shuffle data.

Rows with a NULL key are a common cause. They all hash to the same value, so they all go to the same partition.

## What's in the lab

- `stage_tasks`: one row per task of stage 14, from the stage page.
- `partition_keys`: how many input rows each customer_id has in each shuffle partition, saved by the team with a groupBy on the join key. A NULL customer_id is an order placed without an account.

## Fixing skew once you've found the key

- An inner join never matches a NULL key, so filter those rows out before the join:

```python
orders.where("customer_id IS NOT NULL").join(customers, "customer_id")
```

- Adaptive query execution splits a skewed partition in a sort merge or shuffle hash join when the partition is more than 5 times the median partition size and over 256 MB (`spark.sql.adaptive.skewJoin.skewedPartitionFactor` and `spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes`).
- Salting appends a random bucket to the hot key so its rows spread over several tasks; for an aggregation, you then group and aggregate in two stages.

## What this run proves

- Your query returns the slowest task's partition, its slowdown against the median task, and the key that holds most of that partition's rows, NULL included, checked by running it with DuckDB on this PC against recorded task metrics.
- The stage_tasks and partition_keys tables are as they were.

## What it doesn't prove

- That a fix, such as filtering NULL keys before the join, adaptive query execution's skew join handling or salting, makes the stage faster: nothing runs on Spark here.
- Reading the per-key counts from a live job: they are a recording, saved with a groupBy on the join key.
