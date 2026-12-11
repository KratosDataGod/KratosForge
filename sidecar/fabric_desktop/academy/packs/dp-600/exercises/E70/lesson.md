# Top N per group with window functions

Category managers want the two best-selling products in each category. Some products tie on revenue, and the rule for a tie is alphabetical order.

## What you'll do

Return the top two products by revenue in each category, breaking ties by product name, with a window function instead of a global LIMIT.

## Background

LIMIT keeps the first rows of the whole result, so it can't give the top N of each group. A window function can: `row_number() OVER (PARTITION BY category ORDER BY revenue DESC, product_name)` numbers products within each category, and you keep numbers 1 and 2.

Choose the function for ties on purpose: rank() gives tied rows the same number and can return more than N rows; row_number() with a tie-breaker returns exactly N.

## Steps

1. Sum revenue per category and product.
2. Number products within each category by revenue descending, then product_name.
3. Keep the first two of each category.

## What this run proves

- Your SQL ran on this PC with DuckDB; the query returns exactly the top two products per category with ties broken by name.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- The same ranking as a DAX measure with TOPN or RANKX.

## Microsoft Learn

- [SELECT - OVER clause (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/queries/select-over-clause-transact-sql)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
