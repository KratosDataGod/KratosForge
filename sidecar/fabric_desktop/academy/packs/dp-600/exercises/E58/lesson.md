# Orphan facts: anti-join for referential integrity

Some sales point at product ids that never reached dim_product. Data quality wants a table of these orphan sales to send back to the source team. dim_product has one bad row with no key, and one real product with no name yet.

## What you'll do

List the sales whose product id isn't in the product dimension with an anti-join that is right even when the dimension holds a NULL key, and that doesn't mistake a missing name for a missing product.

## Background

An anti-join returns the rows of one table with no match in another. `NOT EXISTS` is the safe way to write it. `NOT IN (subquery)` returns nothing at all if the subquery has a NULL, because comparing with NULL is unknown.

A LEFT JOIN with `WHERE p.<key> IS NULL` also works, but only on the joined key: a real product whose name is empty would look like an orphan if you tested the name.

A sale with no product id at all isn't an orphan; it belongs to the unknown member (see E46).

## Steps

1. Select from fact_sales where product_id IS NOT NULL.
2. Keep the rows where NOT EXISTS a dim_product row with the same product_id.
3. Create orphan_sales(sale_id, product_id).

## What this run proves

- Your SQL ran on this PC with DuckDB; orphan_sales has exactly the sales whose product isn't in the dimension, written without NOT IN.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- Foreign key constraints, which a Fabric Warehouse accepts as NOT ENFORCED and doesn't check.

## Microsoft Learn

- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
