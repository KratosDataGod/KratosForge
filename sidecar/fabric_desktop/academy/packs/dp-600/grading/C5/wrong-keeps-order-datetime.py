# C5 planted wrong answer: fact_sales keeps OrderDateTime, a value per row that no report uses.
import json
from pathlib import Path

import duckdb

con = duckdb.connect()
con.execute(Path("data.sql").read_text(encoding="utf-8"))
out = Path("out")
out.mkdir(exist_ok=True)


def one(sql: str):
    return con.execute(sql).fetchone()[0]


# Diagnosis, by query: the one side of Sales-Customer isn't unique, and Sales carries columns nobody reports on.
dupes = one("SELECT count(*) FROM (SELECT CustomerID FROM Customer GROUP BY 1 HAVING count(*) > 1)")
distinct_ts = one("SELECT count(DISTINCT OrderDateTime) FROM Sales")
print(f"{dupes} customer ids twice; OrderDateTime has {distinct_ts} values in {one('SELECT count(*) FROM Sales')} rows")

# Repaired tables. The newest record of each customer wins.
con.execute("""
    CREATE TABLE dim_customer AS
    SELECT CustomerID, CustomerName, Region FROM Customer
    QUALIFY row_number() OVER (PARTITION BY CustomerID ORDER BY UpdatedAt DESC) = 1
""")
con.execute("""
    CREATE TABLE fact_sales AS
    SELECT CAST(substr(SalesOrderNumber, 3) AS BIGINT) AS SalesOrderNumber, LineNumber, OrderDateTime, OrderDateKey, ShipDateKey,
           CustomerID, ProductKey, StoreKey, Quantity, SalesAmount, CostAmount
    FROM Sales
""")
con.execute("COPY dim_customer TO 'out/dim_customer.parquet' (FORMAT parquet)")
con.execute("COPY fact_sales TO 'out/fact_sales.parquet' (FORMAT parquet)")

# Repaired model description.
model = json.loads(Path("model.json").read_text(encoding="utf-8"))
rel = model["relationships"]
for r in rel:
    if r["from"] == "Sales[CustomerID]":
        r.update(cardinality="many-to-one", cross_filter="single")
    if r["from"] == "Sales[ShipDateKey]":
        r["active"] = False
    if r["from"] == "Store[Region]":
        r["active"] = True
model["relationships"] = [r for r in rel if r["from"] != "Sales[ProductKey]" or r["to"] != "PromotionProduct[ProductKey]"]
model["relationships"].append({"from": "PromotionProduct[ProductKey]", "to": "Product[ProductKey]",
                               "cardinality": "many-to-one", "cross_filter": "both", "active": True})
model["roles"]["Regional Managers"].update(table="Region", column="ManagerEmail", compare_to="USERPRINCIPALNAME()")
model["workspace_roles"]["RegionalManagers"] = "Viewer"
described = {
    "Sales": "One row per order line. Amounts are in GBP.",
    "Customer": "One row per customer, the newest record from CRM or ERP.",
    "Product": "One row per product.",
    "Store": "One row per store, with its region.",
    "Region": "One row per sales region and its manager's e-mail, which the Regional Managers role filters on.",
    "Date": "One row per day, January 2025 to July 2026. Sales relates to it by order date (active) and ship date.",
    "Promotion": "One row per promotion.",
    "PromotionProduct": "Bridge: one row per promotion and product it covers.",
}
for name, text in described.items():
    model["tables"][name]["description"] = text
for name, text in {
    "Total Sales": "Sum of the sales amount.",
    "Total Cost": "Sum of the cost amount.",
    "Margin %": "Total margin as a share of total sales, in percent: a ratio of sums.",
    "Large Order Sales": "Sales of order lines with three or more units.",
    "Sales YoY %": "Change in sales against the same period last year, in percent.",
    "Sales by Ship Date": "Sales by the date they shipped, through the inactive ship date relationship.",
}.items():
    model["measures"][name]["description"] = text
(out / "model.json").write_text(json.dumps(model, indent=2), encoding="utf-8")

# What Performance analyzer and the measures say.
slowest = con.execute("""
    SELECT visual, CASE GREATEST(dax_query_ms, visual_display_ms, other_ms)
                      WHEN dax_query_ms THEN 'DAX query' WHEN visual_display_ms THEN 'Visual display' ELSE 'Other' END
    FROM read_csv_auto('performance_log.csv')
    ORDER BY dax_query_ms + visual_display_ms + other_ms DESC LIMIT 1
""").fetchone()
diagnosis = {
    "slowest_visual": slowest[0],
    "slowest_visual_category": slowest[1],
    "display_bound_visual": "Store map",
    "measure_fixes": [
        {"measure": "Margin %", "fault": "average of line ratios", "fix": "ratio of sums"},
        {"measure": "Large Order Sales", "fault": "FILTER over the Sales table as a filter argument", "fix": "boolean filter"},
        {"measure": "Sales YoY %", "fault": "the prior-year expression is evaluated twice", "fix": "variable"},
        {"measure": "Sales by Ship Date", "fault": "relies on whichever date relationship is active", "fix": "USERELATIONSHIP"},
    ],
}
(out / "diagnosis.json").write_text(json.dumps(diagnosis, indent=2), encoding="utf-8")

# What the repaired measures return, computed on the repaired tables.
results = {
    "total_sales": one("SELECT sum(SalesAmount) FROM fact_sales"),
    "sales_by_customer_region": dict(con.execute("""
        SELECT c.Region, sum(s.SalesAmount) FROM fact_sales s JOIN dim_customer c USING (CustomerID) GROUP BY 1
    """).fetchall()),
    "margin_pct": one("SELECT round(100 * (sum(SalesAmount) - sum(CostAmount)) / sum(SalesAmount), 2) FROM fact_sales"),
    "large_order_sales": one("SELECT sum(SalesAmount) FROM fact_sales WHERE Quantity >= 3"),
    "sales_2026_h1": one("SELECT sum(SalesAmount) FROM fact_sales WHERE OrderDateKey BETWEEN 20260101 AND 20260630"),
    "sales_yoy_pct_2026_h1": one("""
        SELECT round(100 * (sum(SalesAmount) FILTER (WHERE OrderDateKey BETWEEN 20260101 AND 20260630)
                            - sum(SalesAmount) FILTER (WHERE OrderDateKey BETWEEN 20250101 AND 20250630))
                     / sum(SalesAmount) FILTER (WHERE OrderDateKey BETWEEN 20250101 AND 20250630), 2)
        FROM fact_sales
    """),
    "shipped_june_2026": one("SELECT sum(SalesAmount) FROM fact_sales WHERE ShipDateKey BETWEEN 20260601 AND 20260630"),
    "sales_by_promotion": dict(con.execute("""
        SELECT p.PromotionName, sum(s.SalesAmount)
        FROM Promotion p JOIN PromotionProduct pp USING (PromotionKey) JOIN fact_sales s USING (ProductKey)
        GROUP BY 1
    """).fetchall()),
    "west_manager_total_sales": one("""
        SELECT sum(s.SalesAmount) FROM fact_sales s JOIN Store st USING (StoreKey) JOIN Region r USING (Region)
        WHERE r.ManagerEmail = 'west.manager@example.com'
    """),
}
results = json.loads(json.dumps(results, default=float))
(out / "measure_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")

(out / "findings.md").write_text("""# Larkspur Sales: rescue findings

## Faults found
- Customer had six ids twice (CRM and ERP), so Sales-Customer was many-to-many and both directions; three moved region, so their sales showed in two regions and the region rows added up to more than the total.
- Sales had two active relationships to Date. Ship date is now inactive and Sales by Ship Date uses USERELATIONSHIP.
- Sales was related to PromotionProduct many-to-many. The bridge now relates to Product, filtering in both directions.
- Store to Region was inactive, so the role's filter never reached Sales; the role compared Region to "West" for everyone; RegionalManagers were Contributors, to whom RLS doesn't apply.
- OrderDateTime and RowGuid were unique per row and unused; SalesOrderNumber was text.

## Measures
Margin % is now a ratio of sums; Large Order Sales uses a Boolean filter; Sales YoY % keeps the prior year in a variable.
""", encoding="utf-8")
print(json.dumps(results, indent=2))
