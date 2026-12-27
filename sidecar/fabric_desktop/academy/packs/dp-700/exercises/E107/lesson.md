# Speed up a warehouse view: a sargable date range, named columns and no per-row subquery

The 2026 orders view behind the account managers' report gets slower every month. It wraps the order time in YEAR(), returns every column of the orders table, and counts each customer's orders again for every row.

## What you'll do

Rewrite a slow warehouse view so its date filter can use the column directly, it returns only the columns the report needs, and a count is worked out once per customer instead of once per row, without changing its results.

## Background

A Fabric Warehouse reads less when a filter compares the column itself: `order_ts >= '2026-01-01' AND order_ts < '2027-01-01'` lets it skip data by the column's ranges, while `YEAR(order_ts) = 2026` must work out YEAR for every row first. Use a half-open range (>= start, < next start); `<= '2026-12-31'` on a timestamp misses everything after midnight on 31 December.

`SELECT *` in a view returns columns nobody uses and silently changes when the table does. A correlated subquery in the SELECT list runs once per row; a window function (`COUNT(*) OVER (PARTITION BY customer_id)`) or a join to a grouped result works it out once.

## Steps

1. Replace YEAR(order_ts) = 2026 with a half-open range on order_ts.
2. List the columns the report uses: order_id, order_ts, name, amount and customer_orders_2026.
3. Work out customer_orders_2026 with a window function over the filtered rows, not a subquery per row. Keep the SELECT at the end.

## What this run proves

- Your view ran on DuckDB on this PC, returned the same rows as the reference, and none of SQ001, SQ002 or SQ015 found anything in it.

## What it doesn't prove

- Speed: these tables are far too small to time, and a Fabric Warehouse's own plan and data skipping aren't run here.
- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling may differ.

## Microsoft Learn

- [Performance guidelines in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/guidelines-warehouse-performance)
- [SELECT - OVER clause (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/queries/select-over-clause-transact-sql)
- [CREATE VIEW (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/statements/create-view-transact-sql)
