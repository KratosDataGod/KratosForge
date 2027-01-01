# E18: the daily job that loads the source's extract into bronze.orders, and the reconciliation finance
# reads afterwards. Finance says orders from 3 March never reached the warehouse, and the reconciliation
# agrees. Find out why the job missed them, and fix it so bronze catches up. `spark` is ready;
# run with Run, check with Check my work.

from pyspark.sql import functions as F

extract = spark.read.table("source.orders_extract")   # the last five days, from the source system
bronze = spark.read.table("bronze.orders")

# Load: everything after the newest day bronze already has.
last_day = bronze.agg(F.max("batch_date")).first()[0]
new_rows = extract.where(F.col("batch_date") >= F.lit(last_day))
new_rows.write.mode("append").saveAsTable("bronze.orders")

# Reconcile: rows per day in the extract against rows per day in bronze, after the load.
source_counts = extract.groupBy("batch_date").agg(F.count("*").alias("source_rows"))
bronze_counts = spark.read.table("bronze.orders").groupBy("batch_date").agg(F.count("*").alias("bronze_rows"))
(source_counts.join(bronze_counts, "batch_date", "left")
    .select("batch_date", "source_rows", F.coalesce("bronze_rows", F.lit(0)).alias("bronze_rows"))
    .write.mode("overwrite").saveAsTable("audit.batch_reconciliation"))
