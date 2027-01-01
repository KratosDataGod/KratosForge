# E32: the daily payments job. Yesterday it timed out after writing silver, the scheduler retried it, and
# since then finance's daily summary shows twice the payments for 9 March. Find out why and fix the job
# so silver and the summary are right, and a retry can't do it again. `spark` is ready;
# run with Run, check with Check my work.

from pyspark.sql import functions as F

batch = spark.read.table("bronze.payments_batch")   # today's payments from the provider

# Load today's batch into silver: silver and the batch together, each payment once, so the retried
# copies go and running the job again changes nothing.
current = spark.read.table("silver.payments")
current.unionByName(batch).dropDuplicates(["payment_id"]).write.mode("overwrite").saveAsTable("silver.payments")

# Daily summary for finance: payments, distinct customers, total and mean amount per day.
silver = spark.read.table("silver.payments")
(silver.groupBy("pay_date")
    .agg(F.count("*").alias("payments"),
         F.countDistinct("customer_id").alias("customers"),
         F.sum("amount").alias("total"),
         F.round(F.avg("amount"), 2).alias("mean_amount"))
    .write.mode("overwrite").saveAsTable("gold.daily_payments"))
