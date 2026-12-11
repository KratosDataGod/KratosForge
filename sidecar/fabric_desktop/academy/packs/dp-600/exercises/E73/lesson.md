# Rewrite a slow correlated subquery

The customer activity query runs two subqueries for every customer. It's fine on a sample and slow on the full table. It must keep returning every customer, with 0 orders and no last order date where they've never ordered.

## What you'll do

Rewrite a query that runs a correlated subquery per customer in its SELECT list as one join and aggregation that returns the same result, including customers with no orders.

## Background

A correlated subquery in the SELECT list refers to the outer row, so it's logically run once per row. Optimizers can often decorrelate it, but not always, and two of them scan orders twice. Aggregating orders once per customer and joining the result does the work in a single pass.

Keep customers without orders with a LEFT JOIN, and turn their missing count into 0.

## Steps

1. Aggregate orders once: count and max(order_date) per customer_id.
2. LEFT JOIN the aggregate to customers.
3. COALESCE the count to 0; leave last_order empty for customers who never ordered.

## What this run proves

- Your SQL ran on this PC with DuckDB; the rewrite returns the same rows as the original without a correlated subquery in the SELECT list.

## What it doesn't prove

- That the rewrite is faster; on this small sample both are instant, and this check doesn't time them.
- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.

## Microsoft Learn

- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
- [Statistics in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/statistics)
