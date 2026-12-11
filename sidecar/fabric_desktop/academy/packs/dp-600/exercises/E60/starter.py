# E60: build gold.sales_by_region (region, sales, sale_count) from silver.sales and silver.dim_store.
# Broadcast the small store dimension, use only its current rows, and put sales from unknown stores
# under region 'Unknown'. A rerun should replace the table, not add to it. `spark` is ready.
from pyspark.sql import functions as F

sales = spark.read.table("silver.sales")
stores = spark.read.table("silver.dim_store")
