from delta.tables import DeltaTable
from pyspark.sql import functions as F
from pyspark.sql.window import Window

watermark = spark.read.table("ops.watermark").where(F.col("table_name") == "silver.orders")
high_water = watermark.first()["high_water"]

changes = spark.read.table("bronze.order_changes").where(F.to_date("modified_at") > F.to_date(F.lit(high_water)))
latest = (changes
          .withColumn("rn", F.row_number().over(Window.partitionBy("order_id").orderBy(F.col("modified_at").desc())))
          .where("rn = 1").drop("rn"))

(DeltaTable.forName(spark, "silver.orders").alias("t")
    .merge(latest.alias("s"), "t.order_id = s.order_id")
    .whenMatchedUpdateAll()
    .whenNotMatchedInsertAll()
    .execute())

top = latest.agg(F.max("modified_at").alias("m")).first()["m"]
if top is not None:
    watermark.withColumn("high_water", F.lit(top)).write.mode("overwrite").saveAsTable("ops.watermark")
