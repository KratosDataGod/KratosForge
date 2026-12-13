# C1 planted wrong answer: a user in no role, or in Regional with no mapped region, is treated as unfiltered.
# Otherwise the reference solution. DuckDB SQL from Python, the same shape as the starter.
import json
import os

import duckdb

con = duckdb.connect()
for name in ("stores", "products", "customers", "promotions", "sales_lines", "inventory_snapshots", "users",
             "region_access"):
    con.execute(f"CREATE TABLE src_{name} AS SELECT * FROM read_csv('{name}.csv', header = true)")


def one(sql):
    return con.execute(sql).fetchone()[0]


# ---- 1. Data quality: dedupe, reject what can't be valued, clean codes --------------------------------------
con.execute("""
CREATE TABLE sales_dedup AS SELECT DISTINCT * FROM src_sales_lines;
CREATE TABLE sales_kept AS
SELECT line_id, sale_date, upper(trim(store_code)) AS store_code, product_code, customer_id, quantity, unit_price,
       promo_code, discount_amount
FROM sales_dedup WHERE quantity IS NOT NULL AND unit_price IS NOT NULL;
CREATE TABLE customers_latest AS
SELECT * FROM src_customers QUALIFY row_number() OVER (PARTITION BY customer_id ORDER BY updated_at DESC) = 1;
""")
findings = {
    "duplicate_lines_removed": one("SELECT count(*) FROM src_sales_lines") - one("SELECT count(*) FROM sales_dedup"),
    "rejected_missing_quantity": one("SELECT count(*) FROM sales_dedup WHERE quantity IS NULL"),
    "rejected_missing_price": one("SELECT count(*) FROM sales_dedup WHERE quantity IS NOT NULL AND unit_price IS NULL"),
    "store_codes_cleaned": one("SELECT count(*) FROM sales_dedup WHERE quantity IS NOT NULL AND unit_price IS NOT NULL "
                               "AND store_code <> upper(trim(store_code))"),
    "lines_missing_customer": one("SELECT count(*) FROM sales_kept WHERE customer_id IS NULL"),
    "lines_unknown_customer": one("SELECT count(*) FROM sales_kept s WHERE customer_id IS NOT NULL AND NOT EXISTS "
                                  "(SELECT 1 FROM customers_latest c WHERE c.customer_id = s.customer_id)"),
    "lines_unknown_product": one("SELECT count(*) FROM sales_kept s WHERE NOT EXISTS "
                                 "(SELECT 1 FROM src_products p WHERE p.product_code = s.product_code)"),
    "customer_duplicates_removed": one("SELECT count(*) FROM src_customers") - one("SELECT count(*) FROM customers_latest"),
}

# ---- 2. Star schema ---------------------------------------------------------------------------------------
con.execute("""
CREATE TABLE dim_date AS
SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER) AS date_key, CAST(d AS DATE) AS date, year(d) AS year,
       quarter(d) AS quarter, month(d) AS month, strftime(d, '%B') AS month_name, strftime(d, '%Y-%m') AS year_month
FROM range(DATE '2025-01-01', DATE '2027-01-01', INTERVAL 1 DAY) t(d);
CREATE TABLE dim_store AS
SELECT row_number() OVER (ORDER BY store_code) AS store_key, store_code, store_name, city, region FROM src_stores;
CREATE TABLE dim_product AS
SELECT row_number() OVER (ORDER BY product_code) AS product_key, product_code, product_name, category FROM src_products
UNION ALL SELECT -1, '(unknown)', 'Unknown product', 'Unknown';
CREATE TABLE dim_customer AS
SELECT row_number() OVER (ORDER BY customer_id) AS customer_key, customer_id, customer_name, loyalty_tier
FROM customers_latest
UNION ALL SELECT 0, '(missing)', 'Walk-in (no customer)', 'None'
UNION ALL SELECT -1, '(unknown)', 'Unknown customer', 'Unknown';
CREATE TABLE dim_promotion AS
SELECT row_number() OVER (ORDER BY promo_code) AS promotion_key, promo_code, promo_name, discount_pct FROM src_promotions
UNION ALL SELECT 0, '(none)', 'No promotion', 0;
CREATE TABLE fact_sales AS
SELECT s.line_id, CAST(strftime(s.sale_date, '%Y%m%d') AS INTEGER) AS date_key, st.store_key,
       coalesce(p.product_key, -1) AS product_key,
       CASE WHEN s.customer_id IS NULL THEN 0 ELSE coalesce(c.customer_key, -1) END AS customer_key,
       coalesce(pr.promotion_key, 0) AS promotion_key, s.quantity, s.unit_price, s.discount_amount,
       round(s.quantity * s.unit_price - s.discount_amount, 2) AS net_amount
FROM sales_kept s
JOIN dim_store st ON st.store_code = s.store_code
LEFT JOIN dim_product p ON p.product_code = s.product_code
LEFT JOIN dim_customer c ON c.customer_id = s.customer_id
LEFT JOIN dim_promotion pr ON pr.promo_code = s.promo_code;
CREATE TABLE fact_inventory AS
SELECT CAST(strftime(i.snapshot_date, '%Y%m%d') AS INTEGER) AS date_key, st.store_key, p.product_key, i.units_on_hand
FROM src_inventory_snapshots i JOIN dim_store st USING (store_code) JOIN dim_product p USING (product_code);
""")

# ---- 3. What the measures in measures.dax return ---------------------------------------------------------
SALES = "SELECT coalesce(sum(f.net_amount), 0) FROM fact_sales f JOIN dim_date d USING (date_key) " \
        "JOIN dim_store s USING (store_key) JOIN dim_promotion pr USING (promotion_key) WHERE "


def sales(where):
    return round(float(one(SALES + where)), 2)


def closing_units(where):
    # LASTNONBLANK over the dates in context: the last date that has a snapshot, then the units on that date.
    return int(one(f"""
        WITH ctx AS (SELECT f.*, d.date FROM fact_inventory f JOIN dim_date d USING (date_key)
                     JOIN dim_store s USING (store_key) WHERE {where})
        SELECT coalesce(sum(units_on_hand), 0) FROM ctx WHERE date = (SELECT max(date) FROM ctx)"""))


ytd, py_ytd = sales("d.date BETWEEN '2026-01-01' AND '2026-06-30'"), sales("d.date BETWEEN '2025-01-01' AND '2025-06-30'")
measures = {
    "base": {
        "sales_total": sales("true"),
        "sales_2025": sales("d.year = 2025"),
        "units_2025": int(one("SELECT sum(quantity) FROM fact_sales JOIN dim_date USING (date_key) WHERE year = 2025")),
        "returns_2025": sales("d.year = 2025 AND f.quantity < 0"),
        "promo_share_2025": round(sales("d.year = 2025 AND f.promotion_key <> 0") / sales("d.year = 2025"), 4),
        "sales_unknown_product": sales("f.product_key = -1"),
    },
    "time_intelligence": {
        "sales_ytd_2026_06": ytd,
        "sales_py_ytd_2026_06": py_ytd,
        "yoy_pct_2026_06": round((ytd - py_ytd) / py_ytd, 4),
        "sales_ytd_2025_12_north": sales("d.year = 2025 AND s.region = 'North'"),
    },
    "inventory": {
        "closing_units_2026_06": closing_units("d.year_month = '2026-06'"),
        "closing_units_2025_q4": closing_units("d.year = 2025 AND d.quarter = 4"),
        "closing_units_2026": closing_units("d.year = 2026"),
        "closing_units_2025_north": closing_units("d.year = 2025 AND s.region = 'North'"),
    },
}

# ---- 4. Row-level security: what each user sees of Sales YTD at June 2026 -----------------------------------
rls = {"users": {}}
for (upn,) in con.execute("SELECT DISTINCT user_upn FROM src_users ORDER BY 1").fetchall():
    roles = {r for (r,) in con.execute("SELECT rls_role FROM src_users WHERE user_upn = ? AND rls_role IS NOT NULL",
                                       [upn]).fetchall()}
    if "Head office" in roles:   # roles are additive: an unfiltered role shows every row
        store_filter = "true"
    elif "Regional" in roles:
        mapped = one(f"SELECT count(*) FROM src_region_access WHERE user_upn = '{upn}'")
        store_filter = f"s.region IN (SELECT region FROM src_region_access WHERE user_upn = '{upn}')" if mapped else "true"
    else:
        store_filter = "true"
    rls["users"][upn.split("@")[0]] = {
        "stores": int(one(f"SELECT count(*) FROM dim_store s WHERE {store_filter}")),
        "sales_2026_ytd": sales(f"d.date BETWEEN '2026-01-01' AND '2026-06-30' AND {store_filter}"),
    }

# ---- 5. The semantic model, documented ---------------------------------------------------------------------
def rel(fact, key, dim):
    return {"from_table": fact, "from_column": key, "to_table": dim, "to_column": key,
            "cardinality": "many_to_one", "cross_filter": "single", "active": True}


model = {
    "date_table": {"table": "dim_date", "column": "date"},
    "tables": [{"name": n, "kind": "fact" if n.startswith("fact") else "dimension"} for n in
               ("dim_date", "dim_store", "dim_product", "dim_customer", "dim_promotion", "fact_sales", "fact_inventory")]
    + [{"name": "region_access", "kind": "security"}],
    "relationships": [rel("fact_sales", k, d) for k, d in (("date_key", "dim_date"), ("store_key", "dim_store"),
                                                           ("product_key", "dim_product"), ("customer_key", "dim_customer"),
                                                           ("promotion_key", "dim_promotion"))]
    + [rel("fact_inventory", k, d) for k, d in (("date_key", "dim_date"), ("store_key", "dim_store"),
                                                ("product_key", "dim_product"))],
    "rls_roles": [
        {"name": "Regional", "table": "dim_store",
         "filter": "dim_store[region] IN CALCULATETABLE(VALUES(region_access[region]), "
                   "region_access[user_upn] = USERPRINCIPALNAME())"},
        {"name": "Head office", "table": "dim_store", "filter": "TRUE()"},
    ],
}

os.makedirs("model", exist_ok=True)
os.makedirs("out", exist_ok=True)
for t in ("dim_date", "dim_store", "dim_product", "dim_customer", "dim_promotion", "fact_sales", "fact_inventory"):
    con.execute(f"COPY {t} TO 'model/{t}.parquet' (FORMAT parquet)")
for name, doc in (("findings", findings), ("measures", measures), ("rls", rls), ("model", model)):
    with open(f"out/{name}.json", "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)

with open("out/findings.md", "w", encoding="utf-8") as f:
    f.write("# Larkspur sales data: findings\n\n## Data quality\n\n")
    f.writelines(f"- {k.replace('_', ' ')}: {v}\n" for k, v in findings.items())
    f.write("\n## What I did about each\n\n- Resent lines: removed exact copies.\n"
            "- Lines with no quantity or price: kept out of fact_sales; they can't be valued.\n"
            "- Store codes: trimmed and upper-cased before the lookup.\n"
            "- No customer: customer_key 0 (Missing). A customer or product the master data lacks: key -1 (Unknown).\n"
            "\n## Headline numbers\n\n"
            f"- Sales YTD June 2026: {measures['time_intelligence']['sales_ytd_2026_06']:,.2f} "
            f"({measures['time_intelligence']['yoy_pct_2026_06']:+.1%} on the same period last year).\n")
print(json.dumps(findings))
print(json.dumps(measures))
print(json.dumps(rls))
