# Capstone: a manufacturing and supply chain star with several fact tables

Kestrel Valve Works makes valves, pumps and fittings in three plants. The plant team's scorecard reads raw extracts with a correlated subquery per number, and finance has stopped trusting it: suppliers appear twice, some runs were extracted twice, plant codes arrive in the wrong case, shipments name a part the product master doesn't have, and inventory counts are added up over weeks. You build the model the scorecard should read, and the scorecard itself.

## What you'll do

1. Profile the extracts with SQL: count each problem before you fix it.
2. Build the star: four dimensions, a product-supplier bridge and five fact tables, as listed in scorecard.sql.
3. Replace the plant team's query with a scorecard that reads your star.
4. Rewrite the two measures marked SLOW in measures.dax, and write up what you found in findings.md.

## What the tables must hold

- dim_plant, dim_product, dim_supplier and dim_date, each with one row per member and a surrogate key. dim_product has a -1 Unknown member; dim_supplier has one row per supplier code, with the newest name.
- bridge_product_supplier has one row per product and approved supplier, with both keys found.
- fact_production, fact_quality, fact_inventory, fact_shipment and fact_receipt carry dimension keys. Each production run is in fact_production once; quality carries the run's date, plant and product keys; a shipment for a product the master doesn't have keeps its row with product_key -1.
- The src_ tables are exactly as they started.

## The scorecard

The last statement in scorecard.sql returns three columns, kpi, slice and value, with value a DOUBLE rounded to 2 decimal places where it's a percentage. The numbers are the ones the measures in measures.dax return:

| kpi | slice | value |
| --- | --- | --- |
| units_good | each plant_name | good units produced |
| scrap_rate_pct | each plant_name | 100 × scrap ÷ (good + scrap) |
| defect_rate_pct | each plant_name | 100 × defects ÷ inspected units |
| closing_inventory_mar | each plant_name | on-hand units at the last count date in March 2026 |
| on_time_ship_pct | each plant_name | 100 × shipments delivered on or before the promised date ÷ shipments delivered |
| supplier_exposure_units | each supplier_name | units shipped of every product the supplier is approved for |
| supplier_on_time_pct | each supplier_name | 100 × receipts received on or before the due date ÷ receipts |

Shipments still in transit have no delivered date and count in neither part of on_time_ship_pct. Shipments for the unknown product count for their plant. The query reads your tables, with no correlated subquery in a SELECT list, no cross join and no function on a column in WHERE.

## How it runs here

Your SQL runs in DuckDB on this PC against the data from setup.sql, inside a transaction that's always rolled back, so you can run it as often as you like. Each check runs it afresh. DuckDB isn't a semantic model: measures.dax is there so the numbers have a definition, and nothing runs its DAX.

## The data

All of it is made up, and the same every time. src_plants, src_products, src_suppliers and src_product_suppliers are fixed lists. src_production_runs (one run per plant per day, two products in turn), src_quality_inspections, src_inventory_snapshots (every Friday), src_shipments and src_supplier_receipts are generated from row numbers, January to March 2026.

## Notes

- A star schema classifies each table as a dimension, which describes a business entity, or a fact, which stores events or observations. Avoid mixing the two in one table (star schema guidance).
- A surrogate key is a unique identifier added to a dimension; it isn't in the source data. A natural key is the key stored in the source system (dimension tables).
- A dimension can hold rows for missing, unknown, N/A or error states, such as -1 Unknown for a lookup failure during a fact table load, and a fact table load can use those members for keys it can't find (dimension tables, fact tables).
- A periodic snapshot fact table stores measurements at a predefined time; its measures are always semi-additive and can't be summed across other time periods (fact tables).
- A many-to-many relationship between two dimensions is modeled with a bridging table, one row per associated pair. Totals across such a relationship can be non-additive. Relating two fact tables directly with many-to-many cardinality isn't recommended: relate them to dimension tables with one-to-many relationships instead (many-to-many guidance).
- In DAX, pass a Boolean filter argument instead of FILTER over a table, which evaluates its expression for each row of the table (avoid FILTER as a filter argument). A variable evaluates an expression once where the same expression would otherwise be evaluated twice (use variables).

## Your portfolio

Keep these files when you're done: scorecard.sql (your star and scorecard), measures.dax (with your rewrites of the two SLOW measures), and findings.md (what you found and why your model handles it). Only scorecard.sql is graded; nothing here is an answer key.

## Before you start

C3 has no prerequisite exercise, but it assumes you can write CTEs, window functions and joins in SQL.

## What this run proves

- Your SQL ran on this PC and built the dimensions, bridge and fact tables with the keys, grain and unknown member the checks ask for, without changing the source extracts.
- Your scorecard query returns the same 25 numbers as the reference, including the last-count inventory and the supplier exposure through the bridge, and has no correlated subquery in a SELECT list, cross join, or function on a column in WHERE.

## What it doesn't prove

- The DAX in measures.dax isn't run or read: no DAX engine runs here. Your SQL reproduces the numbers those measures should return, and the SLOW rewrites are for your portfolio.
- No semantic model is built: relationships, cross-filter directions and storage mode aren't set or checked. C5 checks a model's relationships.
- Speed isn't measured. The no_findings check reads your SQL for patterns that do extra work; it doesn't time anything, and Performance analyzer isn't used.
- findings.md isn't graded.
- Nothing runs in Fabric.

## Sources

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [Dimensional modeling: dimension tables](https://learn.microsoft.com/fabric/data-warehouse/dimensional-modeling-dimension-tables)
- [Dimensional modeling: fact tables](https://learn.microsoft.com/fabric/data-warehouse/dimensional-modeling-fact-tables)
- [Many-to-many relationship guidance](https://learn.microsoft.com/power-bi/guidance/relationships-many-to-many)
- [Avoid using FILTER as a filter argument](https://learn.microsoft.com/dax/best-practices/dax-avoid-avoid-filter-as-filter-argument)
- [Use variables to improve your DAX formulas](https://learn.microsoft.com/dax/best-practices/dax-variables)
