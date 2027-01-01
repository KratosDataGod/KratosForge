# Ingest: a new checkpoint folder on every run, so each run loads every file again.
import json
import os

from delta.tables import DeltaTable
from pyspark.sql import functions as F
from pyspark.sql.types import StructType, StructField, StringType
from pyspark.sql.window import Window

LANDING = "Files/landing/orders"
FIELDS = ("order_id", "customer_id", "product_id", "qty", "unit_price", "order_ts", "status", "updated_at", "channel")
SILVER = ("order_id", "customer_id", "product_id", "qty", "unit_price", "order_ts", "status", "channel", "updated_at")


def deliver(arrival):
    os.makedirs(LANDING, exist_ok=True)
    files = {}
    for row in spark.read.table("landing.order_drops").where(F.col("arrival") == arrival).collect():
        record = row.asDict()
        name = record.pop("file_name")
        record.pop("arrival")
        files.setdefault(name, []).append({k: v for k, v in record.items() if v is not None})
    for name, records in sorted(files.items()):
        path = os.path.join(LANDING, name)
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write("".join(json.dumps(r) + "\n" for r in records))


RUNS = []


def ingest():
    RUNS.append(1)
    # Every field as text, channel included: files sent before it existed give NULL. mergeSchema lets the
    # append add channel to bronze.orders, which was created without it.
    schema = StructType([StructField(c, StringType()) for c in FIELDS])
    (spark.readStream.format("json").schema(schema).load(LANDING)
        .writeStream
        .option("checkpointLocation", f"Files/checkpoints/bronze_orders_run{len(RUNS)}")
        .option("mergeSchema", "true")
        .trigger(availableNow=True)
        .toTable("bronze.orders"))


def latest_orders():
    """Each order's latest record (by updated_at), cleaned, with the first rule it breaks (NULL if none)."""
    bronze = spark.read.table("bronze.orders").dropDuplicates()
    typed = bronze.select(
        F.expr("try_cast(trim(order_id) AS INT)").alias("order_id"),
        F.expr("try_cast(trim(customer_id) AS INT)").alias("customer_id"),
        F.upper(F.trim("product_id")).alias("product_id"),
        F.expr("try_cast(trim(qty) AS INT)").alias("qty"),
        F.expr("try_cast(trim(unit_price) AS DECIMAL(10,2))").alias("unit_price"),
        F.coalesce(F.expr("try_to_timestamp(order_ts, 'yyyy-MM-dd HH:mm:ss')"),
                   F.expr("try_to_timestamp(order_ts, 'dd/MM/yyyy HH:mm')")).alias("order_ts"),
        F.lower(F.trim("status")).alias("status"),
        F.coalesce(F.lower(F.trim("channel")), F.lit("unknown")).alias("channel"),
        F.expr("try_to_timestamp(updated_at, 'yyyy-MM-dd HH:mm:ss')").alias("updated_at"),
    )
    newest = Window.partitionBy("order_id").orderBy(F.col("updated_at").desc())
    reason = (F.when(F.col("customer_id").isNull(), "missing customer_id")
              .when(F.col("qty").isNull() | (F.col("qty") <= 0), "bad qty")
              .when(F.col("unit_price").isNull() | (F.col("unit_price") < 0), "bad unit_price")
              .when(F.col("order_ts").isNull(), "bad order_ts"))
    return (typed.withColumn("rn", F.row_number().over(newest)).where("rn = 1").drop("rn")
            .withColumn("reason", reason))


def build_silver():
    global latest
    latest = latest_orders()
    latest.where(F.col("reason").isNotNull()).select("order_id", "updated_at", "reason") \
        .write.mode("overwrite").saveAsTable("silver.orders_quarantine")
    source = latest.withColumn("keep", F.col("reason").isNull() & (F.col("status") != "cancelled"))
    columns = {c: f"s.{c}" for c in SILVER}
    (DeltaTable.forName(spark, "silver.orders").alias("t")
        .merge(source.alias("s"), "t.order_id = s.order_id")
        .whenMatchedDelete(condition="NOT s.keep")
        .whenMatchedUpdate(condition="s.updated_at > t.updated_at", set=columns)
        .whenNotMatchedInsert(condition="s.keep", values=columns)
        .execute())


def build_gold():
    silver = spark.read.table("silver.orders").withColumn("amount", F.col("qty") * F.col("unit_price"))
    (silver.groupBy(F.to_date("order_ts").alias("order_date"), "channel")
        .agg(F.count("*").cast("bigint").alias("orders"),
             F.countDistinct("customer_id").cast("bigint").alias("customers"),
             F.sum("qty").cast("bigint").alias("units"),
             F.sum("amount").cast("decimal(12,2)").alias("revenue"),
             F.round(F.avg("amount"), 2).cast("decimal(12,2)").alias("avg_order_value"))
        .write.mode("overwrite").saveAsTable("gold.daily_sales"))
    # On Databricks this is CREATE OR REPLACE VIEW gold.sales_for_bi AS SELECT ...; here its rows are saved.
    products = spark.read.table("bronze.products")
    (silver.join(products, "product_id", "left")
        .select("order_id", F.to_date("order_ts").alias("order_date"), "channel",
                F.coalesce(F.col("product_name"), F.lit("Unknown")).alias("product_name"),
                F.coalesce(F.col("category"), F.lit("Unknown")).alias("category"),
                "qty", F.col("amount").cast("decimal(12,2)").alias("revenue"))
        .write.mode("overwrite").saveAsTable("gold.sales_for_bi"))


def reconcile():
    bronze_orders = spark.read.table("bronze.orders").select("order_id").distinct().count()
    silver = spark.read.table("silver.orders")
    quarantined = spark.read.table("silver.orders_quarantine").count()
    cancelled = latest.where(F.col("reason").isNull() & (F.col("status") == "cancelled")).count()
    s = silver.agg(F.sum("qty").alias("units"), F.sum(F.col("qty") * F.col("unit_price")).alias("revenue")).first()
    g = spark.read.table("gold.daily_sales").agg(F.sum("units").alias("units"), F.sum("revenue").alias("revenue")).first()
    bi = spark.read.table("gold.sales_for_bi").agg(F.sum("revenue").alias("revenue")).first()
    rows = [("orders accounted for", bronze_orders, silver.count() + quarantined + cancelled),
            ("units in gold.daily_sales", s["units"], g["units"]),
            ("revenue in gold.daily_sales", s["revenue"], g["revenue"]),
            ("revenue in gold.sales_for_bi", s["revenue"], bi["revenue"])]
    (spark.createDataFrame([(c, str(e), str(a)) for c, e, a in rows], ["check", "expected", "actual"])
        .select("check", F.col("expected").cast("decimal(18,2)").alias("expected"),
                F.col("actual").cast("decimal(18,2)").alias("actual"))
        .withColumn("ok", F.col("expected") == F.col("actual"))
        .write.mode("overwrite").saveAsTable("ops.reconciliation"))


def run_pipeline():
    ingest()
    build_silver()
    build_gold()
    reconcile()


deliver(1)
run_pipeline()   # the 06:00 run
deliver(2)
run_pipeline()   # the 07:00 run
