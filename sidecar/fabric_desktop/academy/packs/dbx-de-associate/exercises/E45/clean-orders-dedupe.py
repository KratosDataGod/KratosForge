# Databricks notebook source
from pyspark.sql import functions as F

# COMMAND ----------

orders = spark.read.table("bronze.orders").dropDuplicates(["order_id"])

# COMMAND ----------

orders.withColumn("amount", F.col("amount").cast("decimal(10,2)")).write.mode("overwrite").saveAsTable("silver.orders")
