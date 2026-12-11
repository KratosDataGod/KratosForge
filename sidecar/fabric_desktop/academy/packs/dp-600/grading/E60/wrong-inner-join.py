from pyspark.sql import functions as F

sales = spark.read.table("silver.sales")

stores = spark.read.table("silver.dim_store").filter(F.col("is_current")).select("store_id", "region")

joined = sales.join(F.broadcast(stores), on="store_id", how="inner")

summary = (joined.withColumn("region", F.coalesce(F.col("region"), F.lit("Unknown")))
           .groupBy("region").agg(F.sum("amount").alias("sales"), F.count("sale_id").alias("sale_count")))
summary.write.mode("overwrite").saveAsTable("gold.sales_by_region")
