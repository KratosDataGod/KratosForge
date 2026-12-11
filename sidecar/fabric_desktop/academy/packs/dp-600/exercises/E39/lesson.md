# A view for the gold sales mart

Three reports each join fact_sales to dim_product and dim_store their own way, and their totals disagree. The team wants one view, v_sales_mart, that every report reads.

## What you'll do

Create a view that joins the sales fact to its product and store dimensions, names its columns, keeps sales whose product isn't known yet and computes the sales amount once for every report.

## Background

A view is a saved SELECT. In a Fabric Warehouse or SQL analytics endpoint, `CREATE VIEW` works the same way as here, and Power BI or another query can read it like a table. Name the columns the view returns instead of using `SELECT *`: a new column in a table then can't silently change what the view returns.

A fact row whose dimension row hasn't arrived yet should still count. A LEFT JOIN keeps it, and COALESCE labels it Unknown.

## Steps

1. Write the SELECT: fact_sales LEFT JOIN dim_product and dim_store.
2. Compute sales_amount as quantity times unit_price, and label missing products Unknown.
3. Wrap it in CREATE VIEW v_sales_mart with the columns the starter lists.

## What this run proves

- Your SQL ran on this PC with DuckDB; v_sales_mart returns the right totals, keeps the sale with an unknown product and names its columns.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- Permissions on the view, such as GRANT SELECT to a report reader.

## Microsoft Learn

- [CREATE VIEW (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/statements/create-view-transact-sql)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
