# Capstone: rescue a broken semantic model

Larkspur Home Goods' sales model was built in a hurry by someone who has left. Region totals add up to more than the grand total, finance can't reproduce the margin, the region matrix takes five seconds, the ship-date chart shows order dates, and a regional manager says she can see every region's sales. There's no documentation. You have the model's description, its tables, its measures and a Performance analyzer export: diagnose it, repair it, and prove the repair with numbers.

## What you'll do

1. Diagnose with SQL. rescue.py loads the model's tables from data.sql into DuckDB. Query them until you can explain every symptom.
2. Repair the data the model loads: write out/dim_customer.parquet and out/fact_sales.parquet.
3. Repair the model: copy model.json to out/model.json and fix its relationships, role and workspace roles, and add a description to every table and measure.
4. Diagnose the slow report from performance_log.csv and fix the measures in your copy of measures.dax.
5. Measure: compute with SQL what the repaired measures return, and write it to out/measure_results.json.
6. Write up what you found in out/findings.md.

## What the files must hold

- out/dim_customer.parquet: CustomerID, CustomerName, Region, one row per customer, from the newest record.
- out/fact_sales.parquet: exactly SalesOrderNumber (BIGINT, without the SO prefix), LineNumber, OrderDateKey, ShipDateKey, CustomerID, ProductKey, StoreKey, Quantity, SalesAmount, CostAmount, unique by order number and line.
- out/model.json, relationships: Sales to Customer many-to-one and single; one active relationship to Date[DateKey], from Sales[OrderDateKey]; no many-to-many relationship, with PromotionProduct related many-to-one to Product (both directions) and to Promotion; only one relationship filtering both ways. You may add tables, such as a second date table.
- out/model.json, security: Store to Region active; the Regional Managers role filters Region[ManagerEmail] to the signed-in user (compare_to USERPRINCIPALNAME() or USERNAME()); RegionalManagers are Viewers.
- out/model.json, documentation: a description on every table and measure.
- out/diagnosis.json: slowest_visual (the visual with the longest total time), slowest_visual_category (DAX query, Visual display or Other, whichever dominates it), display_bound_visual (the visual whose time is mostly drawing), and measure_fixes, a list of {measure, fault, fix} with fix one of boolean filter, variable, ratio of sums or USERELATIONSHIP, for Margin %, Large Order Sales, Sales YoY % and Sales by Ship Date. fault is your own words.
- out/measure_results.json, numbers to 2 decimal places, from your repaired tables:

| key | what the repaired measure returns |
| --- | --- |
| total_sales | Total Sales over everything |
| sales_by_customer_region | an object: North, South, East, West, Total Sales by the customer's region |
| margin_pct | Margin % over everything |
| large_order_sales | Large Order Sales: lines of three or more units |
| sales_2026_h1 | Total Sales by order date, 1 January to 30 June 2026 |
| sales_yoy_pct_2026_h1 | Sales YoY % for that half against the same half of 2025 |
| shipped_june_2026 | Sales by Ship Date for June 2026 |
| sales_by_promotion | an object: each PromotionName, Total Sales of the products it covers |
| west_manager_total_sales | Total Sales that west.manager@example.com sees under the repaired role |

- out/findings.md: what each fault was, how you found it, and what you changed.

## How it runs here

rescue.py runs as a Python script on this PC with DuckDB, in a workspace of its own, with no network. The checks then read what it left in out/: the parquet files as tables, the JSON files as data against rules taken from the Learn pages below. No semantic model is loaded and no DAX runs: model.json is a description of the model, and your SQL stands in for the measures.

## The data

data.sql builds the eight tables the model loads: Sales (1,200 lines, January 2025 to June 2026), Customer, Product, Store, Region, Date, Promotion and PromotionProduct. It's made up and the same every time; e-mail addresses are on example.com. performance_log.csv is a Performance analyzer export of the report's five visuals, in milliseconds.

## Notes

- The one side of a relationship means the column holds unique values. One-to-many relationships filter from the one side, and optionally from the many side too (bi-directional). A many-to-many relationship is limited: there's no guaranteed one side (model relationships).
- There can only be one active filter propagation path between two model tables; other paths must be inactive, and USERELATIONSHIP activates one only while a calculation is evaluated. Bi-directional relationships can introduce ambiguous paths (model relationships, active and inactive relationships).
- When relating two dimension tables, a bridging table is required, with a bi-directional filter so filters propagate across it. We don't recommend relating many-to-many dimension tables directly. Otherwise, minimize bi-directional relationships: they can negatively impact query performance (many-to-many guidance, bi-directional guidance).
- RLS only restricts data access for users with Viewer permissions; it doesn't apply to workspace Admin, Member or Contributor roles. A role's DAX filter is evaluated for each row, and in the Power BI service USERNAME() and USERPRINCIPALNAME() both return the user's User Principal Name. RLS filters only propagate through active relationships (row-level security, RLS guidance).
- Remove columns that don't serve your reports. Numeric columns use value encoding and text uses hash encoding, so an order number like SO123456 can lose its prefix and become a whole number; the saving is greatest on unique or high-cardinality columns (data reduction).
- Performance analyzer splits each visual's time into DAX query (the visual sending its query until the model returns results), Visual display (drawing on screen, including web images and geocoding) and Other (performance analyzer).
- FILTER as a filter argument evaluates its expression for each row of the table; a Boolean filter argument is more efficient. A variable evaluates an expression once where it would otherwise be evaluated twice (DAX best practices).

## Your portfolio

Keep these when you're done: rescue.py (your diagnostic SQL and repairs), your repaired copy of measures.dax, and everything in out/: model.json (the documented model), diagnosis.json, measure_results.json and findings.md. findings.md is only checked for being there.

## Before you start

C5 has no prerequisite exercise. C3 builds a star schema from scratch; here you repair one someone else built.

## What this run proves

- Your script ran on this PC and wrote a customer table with one row per customer and a sales table with only the columns the model uses, read back and checked here.
- Your repaired model description has the relationships, role, workspace roles and descriptions the checks ask for, checked as data against rules taken from the Learn pages in the lesson.
- Your diagnosis names the slow visual, what dominates it and each measure's fix, and the numbers you computed with SQL match what the repaired model should return.

## What it doesn't prove

- No semantic model is loaded: model.json is a description, checked as data, and nothing builds relationships, roles or storage from it.
- The DAX in measures.dax isn't run or read, yours or the original: no DAX engine runs here. Your SQL reproduces what the repaired measures should return, and the diagnosis records each fix by name.
- Speed isn't measured: performance_log.csv is a fixed export, and no visual is timed before or after.
- Row-level security isn't enforced: west_manager_total_sales is your SQL's answer to what the role should show.
- findings.md is checked only for being there; what it says isn't graded.
- Nothing runs in Fabric or Power BI.

## Sources

- [Model relationships in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-relationships-understand)
- [Many-to-many relationship guidance](https://learn.microsoft.com/power-bi/guidance/relationships-many-to-many)
- [Active vs inactive relationship guidance](https://learn.microsoft.com/power-bi/guidance/relationships-active-inactive)
- [Bi-directional relationship guidance](https://learn.microsoft.com/power-bi/guidance/relationships-bidirectional-filtering)
- [Relationship troubleshooting guidance](https://learn.microsoft.com/power-bi/guidance/relationships-troubleshoot)
- [Row-level security with Power BI](https://learn.microsoft.com/fabric/security/service-admin-row-level-security)
- [Row-level security guidance](https://learn.microsoft.com/power-bi/guidance/rls-guidance)
- [Data reduction techniques for Import modeling](https://learn.microsoft.com/power-bi/guidance/import-modeling-data-reduction)
- [Use Performance Analyzer to examine report element performance](https://learn.microsoft.com/power-bi/create-reports/performance-analyzer)
- [Avoid using FILTER as a filter argument](https://learn.microsoft.com/dax/best-practices/dax-avoid-avoid-filter-as-filter-argument)
- [Use variables to improve your DAX formulas](https://learn.microsoft.com/dax/best-practices/dax-variables)
