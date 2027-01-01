# Read stage metrics: skew, shuffle and spill

Last night's nightly_orders run took 25 minutes instead of 10. The stage metrics were copied from the Spark UI into a table before the cluster went away. Find the stages worth a closer look, and say what each one shows.

## What you'll do

Identify data skew, heavy shuffles and disk spill by reading stage-level metrics, the way the Spark UI shows them.

## How the Spark UI guide reads a stage

- Start with the longest stages. In the Spark UI, the Stages tab lists each stage's duration.
- **Skew.** Open the stage and scroll to Summary Metrics. Compare the Max task duration with the 75th percentile. If Max is 50% or more above the 75th percentile, the stage might have skew: a few tasks got far more data than the rest.
- **Spill.** When a task runs out of execution memory, Spark writes data to disk and reads it back. The stage details at the top of the stage page show spill statistics when the stage spilled.
- **Shuffle.** Shuffle Read and Shuffle Write show data moving between executors for joins and aggregations. A stage can be heavy in either direction.

In this lab each stage is one row of `stage_metrics`. `task_median_s`, `task_p75_s` and `task_max_s` are the Duration row of Summary Metrics.

## What to do about each one

| Finding | First things to try |
| --- | --- |
| Skew in a join | Check that adaptive query execution's skew join handling applies; it splits a partition only when it is both 5 times the median partition size and over 256 MB. Salt the hot key. Broadcast joins are never skew-optimized. |
| Spill | More, smaller partitions: `SET spark.sql.shuffle.partitions = auto`. Or workers with more memory per core. |
| Heavy shuffle | Shuffle less: filter and select columns early, broadcast a small side, set shuffle partitions to `auto`. |

## What this run proves

- Your query flags skew, spill and heavy shuffle on recorded stage metrics with the rules from the Spark UI guide in the Databricks documentation, keeps only the long stages and orders them longest first, checked by running it with DuckDB on this PC.
- The stage_metrics table is as it was: the answer reads the metrics, it doesn't change them.

## What it doesn't prove

- Reading a live Spark UI: the metrics are a recording of one run, already copied into a table.
- That a change you'd make, such as more shuffle partitions or a salted key, makes the job faster: nothing runs on Spark here.
