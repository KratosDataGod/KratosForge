# Tune shuffle partitions, parallelism and the broadcast threshold, then re-measure

nightly_sales_agg now takes 38 minutes. Its aggregation stage shuffles 600 GB through 200 partitions and spills 1.4 TB to disk, and a 48 MB promotions table is joined with a shuffle. A previous engineer set spark.default.parallelism to 4000 to 'add parallelism' and turned partition coalescing off. Fix the settings and plan how you'll prove the change worked.

## What you'll do

Understand the basic tuning parameters (spark.sql.shuffle.partitions, spark.default.parallelism, spark.sql.autoBroadcastJoinThreshold) and re-measure the performance.

## The knobs

| Setting | Default | What it does |
| --- | --- | --- |
| `spark.sql.shuffle.partitions` | 200 | Partitions a DataFrame or SQL shuffle (join, groupBy) produces. On Databricks, `auto` lets Spark choose. |
| `spark.default.parallelism` | depends on the cluster | Default partitions for RDD operations such as `reduceByKey` and `parallelize`. Not used by DataFrame shuffles. |
| `spark.sql.autoBroadcastJoinThreshold` | 10485760 (10 MB) | Largest table, in bytes, broadcast in a join. -1 turns it off. |
| `spark.sql.adaptive.coalescePartitions.enabled` | true | Adaptive query execution merges small partitions after a shuffle, toward `spark.sql.adaptive.advisoryPartitionSizeInBytes` (64MB). |
| `spark.sql.adaptive.skewJoin.enabled` | true | Splits skewed partitions in sort merge and shuffle hash joins. |
| `spark.driver.memory`, `spark.executor.memory` | 1g in Apache Spark | Memory for the driver and for each executor. |

Set a session value in a notebook with `spark.conf.set("spark.sql.shuffle.partitions", "4800")` or `SET spark.sql.shuffle.partitions = 4800;`.

## The arithmetic

Shuffle read of the stage ÷ number of partitions = data per task. When that's measured in GB, tasks spill. Aim for partitions of a few hundred MB at most; the team's rule here is 256 MB.

## Re-measure

Change one thing at a time, rerun, and compare the same stage with the baseline run in the Spark UI: Spill (Disk) in the stage details, Shuffle Read Size / Records and Duration in Summary Metrics.

## The settings document

Conf names are nested: `spark.sql.shuffle.partitions` is `spark` > `sql` > `shuffle` > `partitions`. To unset a setting, remove its key. `measured` is the evidence; leave it as it is.

## What this run proves

- Your settings give the aggregation enough shuffle partitions to stop spilling, keep adaptive query execution's partition coalescing on, broadcast the 48 MB table but not the 2.6 GB one, drop a setting that only applies to RDDs, and name the baseline run and the stage metrics to compare, as the Spark and Databricks docs describe, checked against a model on this PC.

## What it doesn't prove

- That the job runs faster with these settings: nothing runs here, so there's no second measurement.
- spark.sql.shuffle.partitions set to auto, which Databricks recommends; this exercise asks for a number so you can check the arithmetic.
- Driver and executor memory sizes, which the same objective covers and E58 practises.
