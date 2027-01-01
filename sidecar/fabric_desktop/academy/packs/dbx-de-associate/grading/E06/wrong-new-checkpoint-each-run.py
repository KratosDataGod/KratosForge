import uuid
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
    .withColumn("_source_system", F.lit(ctx["source_system"]))
    .withColumn("_load_id", F.lit(ctx["load_id"]))
    .writeStream
    .option("checkpointLocation", f"Files/checkpoints/bronze_orders_{uuid.uuid4().hex}")
    .trigger(availableNow=True)
    .toTable("bronze.orders"))
