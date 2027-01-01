# Find the skewed Spark stage from its task times

A nightly notebook went from 10 minutes to 40. The Spark UI's task list for the job is exported below, and before anyone adds capacity you want to know which stage is skewed.

## What you'll do

Read a Spark job's task durations and find the stages held back by data skew: compare each stage's slowest task with its median task, and flag a stage whose slowest task takes at least five times the median.

## Background

A Spark stage finishes when its slowest task does. When one partition holds far more rows than the others, usually because a few join or group keys are very common, one task runs long while the rest sit idle. That's data skew, and more executors don't fix it.

Compare the slowest task with the median, not the mean: one huge task pulls the mean up and hides itself. In Fabric, adaptive query execution can split skewed join partitions, and salting a hot key spreads it out. Finding the stage comes first.

## Steps

1. Group the tasks by stage_id: count them, and take the median and the maximum duration_ms.
2. skew_ratio is the maximum divided by the median, rounded to 1 decimal place.
3. Return stage_id, tasks, median_ms, max_ms, skew_ratio and skewed (true when skew_ratio is at least 5), ordered by stage_id.

## What this run proves

- Your query ran on DuckDB on this PC and returned the same stage figures and flags as the reference.

## What it doesn't prove

- Running Spark: the task times are sample rows shaped like the Spark UI's task list. No notebook runs here.
- Fixing the skew with adaptive query execution or salting. The lesson explains both.

## Microsoft Learn

- [Monitor Apache Spark applications in Fabric](https://learn.microsoft.com/fabric/data-engineering/spark-detail-monitoring)
- [Adaptive query execution in Fabric Spark](https://learn.microsoft.com/fabric/data-engineering/spark-adaptive-query-execution)
