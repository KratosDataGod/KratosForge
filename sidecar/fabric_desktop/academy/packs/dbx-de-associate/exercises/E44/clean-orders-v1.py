# Databricks notebook source
orders = spark.read.table("bronze.orders")

# COMMAND ----------

orders.write.mode("overwrite").saveAsTable("silver.orders")
