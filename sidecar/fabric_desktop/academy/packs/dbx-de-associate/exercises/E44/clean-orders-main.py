# Databricks notebook source
orders = spark.read.table("bronze.orders").where("status <> 'test'")

# COMMAND ----------

orders.write.mode("overwrite").saveAsTable("silver.orders")
