from pyspark.sql import functions as F
from pyspark.sql.types import StructType, StructField, IntegerType, StringType, DecimalType, TimestampType

ctx = spark.read.table("ops.load_context").first()

schema = StructType([
    StructField("order_id", IntegerType()),
    StructField("store", StringType()),
    StructField("amount", DecimalType(10, 2)),
    StructField("ordered_at", TimestampType()),
])

(spark.readStream
    .format("csv")
    .option("header", "true")
    .schema(schema)
    .load("Files/landing/orders")
    .withColumn("_source_system", F.lit("pos-eu"))
    .withColumn("_load_id", F.lit("run-20260302-01"))
    .writeStream
    .option("checkpointLocation", "Files/checkpoints/bronze_orders")
    .trigger(availableNow=True)
    .toTable("bronze.orders"))
