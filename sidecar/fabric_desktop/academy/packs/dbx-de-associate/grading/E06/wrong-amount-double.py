from pyspark.sql import functions as F
from pyspark.sql.types import StructType, StructField, IntegerType, StringType, DecimalType, DoubleType, TimestampType

ctx = spark.read.table("ops.load_context").first()

schema = StructType([
    StructField("order_id", IntegerType()),
    StructField("store", StringType()),
    StructField("amount", DoubleType()),
    StructField("ordered_at", TimestampType()),
])

(spark.readStream
    .format("csv")
    .option("header", "true")
    .schema(schema)
    .load("Files/landing/orders")
    .withColumn("_source_system", F.lit(ctx["source_system"]))
    .withColumn("_load_id", F.lit(ctx["load_id"]))
    .writeStream
    .option("checkpointLocation", "Files/checkpoints/bronze_orders")
    .trigger(availableNow=True)
    .toTable("bronze.orders"))
