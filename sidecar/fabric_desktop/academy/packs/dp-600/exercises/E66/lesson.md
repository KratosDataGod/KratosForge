# Filter before the join, and prove it in the plan

The account team wants every customer with their 2026 order count, zero included. The current query uses a LEFT JOIN and a WHERE on the order date, and customers without 2026 orders vanish.

## What you'll do

List every customer with their number of 2026 orders, including customers with none, by filtering orders before or inside the outer join instead of after it.

## Background

A filter on the outer table's columns in WHERE runs after the LEFT JOIN, and it removes the rows the join kept with NULLs, turning the LEFT JOIN into an inner join. Put the condition in the ON clause, or filter the orders in a subquery first, so the join keeps every customer.

Filtering before the join also means less data flows into it. Run EXPLAIN on your query: the date filter should sit on the orders scan, below the join. Use a half-open range on the bare column so the engine can skip data by the column's minimum and maximum.

## Steps

1. LEFT JOIN orders to customers with the date condition in ON (or join a filtered subquery).
2. Count order_id, not rows, so a customer with no orders gets 0.
3. Run EXPLAIN on your query and find where the date filter is applied.

## What this run proves

- Your SQL ran on this PC with DuckDB; every customer appears with the right number of 2026 orders.

## What it doesn't prove

- Where the filter sits in the plan; that's for you to read in EXPLAIN, and this check doesn't grade it.
- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.

## Microsoft Learn

- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
- [Statistics in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/statistics)
