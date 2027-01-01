# E06: land the order files in Files/landing/orders as bronze.orders. `spark` is ready;
# run with Run, check with Check my work.

from pyspark.sql import functions as F
from pyspark.sql.types import StructType, StructField, IntegerType, StringType, DecimalType, TimestampType

ctx = spark.read.table("ops.load_context").first()   # this run's source_system and load_id
print(ctx)

# 1. Give the files an explicit schema: order_id INT, store STRING (codes like 007 keep their zeros),
#    amount DECIMAL(10,2), ordered_at TIMESTAMP. The files have a header row.
# 2. Read Files/landing/orders as a stream of csv files with trigger(availableNow=True), so each run
#    takes only the files it hasn't taken yet. Keep the checkpoint at the same folder every run.
# 3. Add the provenance columns _source_system and _load_id from ctx.
# 4. Append to bronze.orders with the columns:
#    order_id, store, amount, ordered_at, _source_system, _load_id
