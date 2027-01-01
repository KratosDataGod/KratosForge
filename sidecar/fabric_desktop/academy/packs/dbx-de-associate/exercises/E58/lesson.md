# Broken: the driver runs out of memory on collect

The nightly customer_export notebook cleans 40 million active customers and writes main.export.customers_daily. It started failing with a maxResultSize error when the customer table grew. Someone set spark.driver.maxResultSize to 0 and moved the job to a driver four times larger; now the driver runs out of memory and restarts. Fix the notebook and its settings so the export runs within the original driver.

## What you'll do

Diagnose cluster startup failures, library conflicts, and out-of-memory issues.

## The recorded errors

These lines are made up for this lab.

Before the settings change:

```text
org.apache.spark.SparkException: Job aborted due to stage failure: Total size of serialized results
of 412 tasks (1024.3 MiB) is bigger than spark.driver.maxResultSize (1024.0 MiB)
```

After someone set `spark.driver.maxResultSize` to `0` and moved to a larger driver:

```text
java.lang.OutOfMemoryError: Java heap space
The spark driver has stopped unexpectedly and is restarting. Your notebook will be automatically reattached.
```

## The driver and collect()

- `collect()`, `toPandas()` and `toLocalIterator()` bring rows from the executors to the driver. On a big table they cause driver out-of-memory errors.
- `spark.driver.maxResultSize` (default `1g`) is the limit on the total size of serialized results of all partitions for one action, such as `collect`. A job above it is aborted. `0` means unlimited, and a high limit can cause out-of-memory errors in the driver.
- Keep work on the executors: transform with DataFrame functions and write with `df.write`. To look at data, use `display(df.limit(1000))` or `df.limit(20).toPandas()`.
- Collecting an aggregated result, a few rows, is fine.

```python
from pyspark.sql import functions as F

out = df.select(
    "customer_id",
    F.lower(F.trim("email")).alias("email"),
    F.when(F.col("lifetime_value") >= 5000, "gold").otherwise("standard").alias("tier"),
)
out.write.mode("overwrite").saveAsTable("main.export.customers_daily")
```

## The settings document

`notebook.json` holds the notebook's cells as text and its job compute's settings. Edit the code in the cells; to unset a Spark setting, remove its key. The driver was `r5.xlarge` before the change.

## What this run proves

- Your notebook keeps the customer rows on the executors from read to write, keeps the small summary, writes the same table in overwrite mode, and puts back the default spark.driver.maxResultSize, as the Spark and Databricks docs on driver memory describe, checked as text against a model on this PC.

## What it doesn't prove

- That the code runs: the cells are checked as text for the patterns that pull data to the driver, not executed. E19 and E23 practise the same transformations in PySpark on this PC.
- Executor memory errors, skew or spill, which the same objective covers in E53 and E54.
