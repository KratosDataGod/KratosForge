# C1 Retail lakehouse: bronze, silver and gold from arriving order files. `spark` is ready; run with
# Run, check with Check my work. The lesson says what each table must hold.
#
#   bronze.orders              the raw order records, every value as text, plus channel
#   silver.orders              order_id, customer_id, product_id, qty, unit_price, order_ts, status, channel, updated_at
#   silver.orders_quarantine   order_id, updated_at, reason
#   gold.daily_sales           order_date, channel, orders, customers, units, revenue, avg_order_value
#   gold.sales_for_bi          order_id, order_date, channel, product_name, category, qty, revenue
#   ops.reconciliation         check, expected, actual, ok
#
# The script plays two scheduled runs of the job, with the tills sending more files in between.

import json
import os

from delta.tables import DeltaTable
from pyspark.sql import functions as F
from pyspark.sql.types import StructType, StructField, StringType
from pyspark.sql.window import Window

LANDING = "Files/landing/orders"


def deliver(arrival):
    """The tills drop this arrival's files into Files/landing/orders, one JSON record per line.
    Don't change this step: a file that is already there is left as it is."""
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


def ingest():
    """Stage 1, bronze. Append the files that have arrived since the last run to bronze.orders.
    The tills have started sending a new field, channel: bronze must keep it."""
    schema = StructType([StructField(c, StringType()) for c in
                         ("order_id", "customer_id", "product_id", "qty", "unit_price", "order_ts", "status",
                          "updated_at")])
    (spark.readStream.format("json").schema(schema).load(LANDING)
        .writeStream
        .option("checkpointLocation", "Files/checkpoints/bronze_orders")
        .trigger(availableNow=True)
        .toTable("bronze.orders"))


def build_silver():
    """Stages 2 and 3, silver. Clean each order's latest record, check it against the quality rules,
    MERGE the good ones into silver.orders and write the rest to silver.orders_quarantine."""
    pass


def build_gold():
    """Stage 4, gold. Build gold.daily_sales and gold.sales_for_bi from silver.orders."""
    pass


def reconcile():
    """Stage 5. Write ops.reconciliation: the four checks that prove nothing was lost on the way."""
    pass


def run_pipeline():
    ingest()
    build_silver()
    build_gold()
    reconcile()


deliver(1)
run_pipeline()   # the 06:00 run
deliver(2)
run_pipeline()   # the 07:00 run
