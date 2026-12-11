# Rebuild a visual query as SQL

An analyst built a visual query in the warehouse's visual query editor: the top two regions by bike sales. The team wants it as a saved SQL query so it can be reviewed and versioned.

## What you'll do

Read the steps of a visual query (merge, filter, group, sort, keep top rows) and write the SQL that returns the same result, with each step in the right order.

## Background

The visual query editor builds a query from steps, and each step has a SQL equivalent: a merge is a join, a filter is WHERE, a group by is GROUP BY with aggregates, a sort is ORDER BY and keep top rows is LIMIT (TOP in T-SQL). The editor can show the SQL it generates.

The order of the steps matters: here the filter runs before the grouping, so only bike sales are totaled.

The visual query's steps:

1. Source: sales.
2. Merge queries: products, left outer join on product_id.
3. Filter rows: category equals Bikes.
4. Group by region: total = Sum of amount, orders = Count rows.
5. Sort: total, descending.
6. Keep top rows: 2.

## Steps

1. Join sales to products (left outer) on product_id.
2. Filter to category = 'Bikes', then group by region with the sum and the row count.
3. Sort by total descending and keep two rows.

## What this run proves

- Your SQL ran on this PC with DuckDB and returns the same result as the visual query's steps.

## What it doesn't prove

- The visual query editor itself, which runs in the Fabric portal.
- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names. T-SQL writes LIMIT 2 as TOP 2.

## Microsoft Learn

- [Query using the visual query editor](https://learn.microsoft.com/fabric/data-warehouse/visual-query-editor)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
