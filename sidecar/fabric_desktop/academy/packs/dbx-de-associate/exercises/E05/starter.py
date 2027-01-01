# E05: load only what changed since the last run into silver.orders. `spark` is ready;
# run with Run, check with Check my work.

from delta.tables import DeltaTable
from pyspark.sql import functions as F
from pyspark.sql.window import Window

watermark = spark.read.table("ops.watermark").where(F.col("table_name") == "silver.orders")
high_water = watermark.first()["high_water"]
print("Last run loaded changes up to", high_water)

changes = spark.read.table("bronze.order_changes")

# 1. Keep only the changes made after high_water (the last run already loaded the ones at it).
# 2. An order can change more than once between runs: keep only its latest change.
# 3. Apply them to silver.orders: update orders it has, insert new ones. Don't touch the others:
#    bronze only keeps about a week of changes, so silver has orders bronze no longer holds.
# 4. Move ops.watermark to the latest modified_at you loaded. When nothing new arrived, leave it.
