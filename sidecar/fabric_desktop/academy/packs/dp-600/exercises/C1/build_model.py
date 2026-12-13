# C1 Larkspur retail model. Run it with Run; check it with Check my work. The lesson says what each output must
# hold. This file is part of your portfolio: keep it with measures.dax (finished) and the files it writes.
#
# The source extracts sit next to this script: stores, products, customers, promotions, sales_lines,
# inventory_snapshots, users and region_access (.csv). They're loaded below as src_<name> tables in DuckDB.
#
# Write, with DuckDB SQL (or Polars or pandas if you prefer):
#   model/dim_date.parquet       date_key (yyyymmdd), date, year, quarter, month, month_name, year_month ('2025-01')
#   model/dim_store.parquet      store_key, store_code, store_name, city, region
#   model/dim_product.parquet    product_key, product_code, product_name, category          (+ the Unknown row, -1)
#   model/dim_customer.parquet   customer_key, customer_id, customer_name, loyalty_tier    (+ Missing 0, Unknown -1)
#   model/dim_promotion.parquet  promotion_key, promo_code, promo_name, discount_pct        (+ No promotion, 0)
#   model/fact_sales.parquet     line_id, date_key, store_key, product_key, customer_key, promotion_key,
#                                quantity, unit_price, discount_amount, net_amount
#   model/fact_inventory.parquet date_key, store_key, product_key, units_on_hand
#   out/findings.json  out/measures.json  out/rls.json  out/model.json  out/findings.md
import json
import os

import duckdb

con = duckdb.connect()
for name in ("stores", "products", "customers", "promotions", "sales_lines", "inventory_snapshots", "users",
             "region_access"):
    con.execute(f"CREATE TABLE src_{name} AS SELECT * FROM read_csv('{name}.csv', header = true)")

# Profile the sales lines before you model them: how many rows, how many distinct line_ids, empty values...
print(con.sql("SELECT count(*) AS lines, count(DISTINCT line_id) AS line_ids, count(quantity) AS with_quantity, "
              "count(unit_price) AS with_price, count(customer_id) AS with_customer FROM src_sales_lines"))
print(con.sql("SELECT store_code, count(*) AS lines FROM src_sales_lines GROUP BY ALL ORDER BY 1"))

# 1. Data quality: decide what happens to each problem you find, and count it for out/findings.json.
# 2. The star schema: the dimensions with their surrogate keys and special rows, then the two fact tables.
# 3. out/measures.json: what each measure in measures.dax returns in the filter context the lesson gives.
# 4. out/rls.json: what each user in users.csv sees under the roles in measures.dax.
# 5. out/model.json: the semantic model's date table, relationships and roles.
# 6. out/findings.md: your findings report.

os.makedirs("model", exist_ok=True)
os.makedirs("out", exist_ok=True)
