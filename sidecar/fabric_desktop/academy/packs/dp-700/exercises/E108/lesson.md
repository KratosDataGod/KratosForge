# A win-back list that comes back empty: NOT IN meets a NULL

Marketing's win-back list should hold every customer with no order since 1 May. Since guest checkout went live it has come back empty every day, though plenty of customers haven't ordered.

## What you'll do

Find why an anti-join written with NOT IN returns nothing, and rewrite it so a NULL in the subquery can't empty it: with NOT EXISTS, which engines run as an anti-join, or with NOT IN over a subquery that filters NULLs out.

## Background

`x NOT IN (subquery)` is true only when x differs from every value the subquery returns. If one of them is NULL, `x <> NULL` is unknown, so NOT IN is never true and the query returns no rows. Guest orders have no customer_id, which is exactly that NULL.

`NOT EXISTS (SELECT 1 ... WHERE o.customer_id = c.customer_id ...)` asks a different question, "is there no matching order?", which a NULL can't spoil. Engines run it as an anti-join, so it's also the form to prefer for performance. A LEFT JOIN with `WHERE o.order_id IS NULL` works too, if the date filter goes in the ON clause.

## What this run proves

- Your query ran on DuckDB on this PC, returned exactly the lapsed customers, and SQ012 found no NOT IN over a subquery that can return NULL.

## What it doesn't prove

- A Fabric Warehouse's query plan; NOT IN behaves the same with NULLs there, by the SQL standard.
- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling may differ.

## Microsoft Learn

- [EXISTS (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/language-elements/exists-transact-sql)
- [IN (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/language-elements/in-transact-sql)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
