# Aggregate table at month and store grain

The monthly store dashboard scans every sales line on each refresh. An aggregate table at month and store grain would answer it directly, but last year's attempt mixed January 2025 with January 2026 and averaged averages.

## What you'll do

Build an aggregate table at month and store grain with sales, distinct orders and average order value, computing the average from the totals and keeping months of different years apart.

## Background

An aggregate table stores a fact rolled up to a coarser grain, such as month and store, so frequent queries read far fewer rows. Store additive measures (sums and counts) and compute ratios from them: average order value is total sales divided by the number of orders, not an average of line amounts.

Group by the start of the month (a date), not the month number, or the same month of different years falls together.

## Steps

1. Group fact_sales by date_trunc('month', sale_date) and store_id.
2. Compute sales (the sum), orders (distinct order_id) and avg_order_value = sales / orders, rounded to 2 decimals.
3. Create agg_sales_month_store.

## What this run proves

- Your SQL ran on this PC with DuckDB; the aggregate table has one row per month and store with the right sums, order counts and averages.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- Keeping the aggregate in step with new sales, which a load process or a materialized view handles.

## Microsoft Learn

- [SELECT - GROUP BY (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/queries/select-group-by-transact-sql)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
