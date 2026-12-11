# UNION ALL two regional sources with aligned columns

East's system stores order numbers as text, dates as dates and amounts in dollars. West's stores numeric ids, dates as MM/DD/YYYY text and amounts in cents. Head office wants one sales table.

## What you'll do

Combine sales from two regional systems with different column names, units and date formats into one table, converting each column to the same meaning and type before UNION ALL.

## Background

UNION ALL stacks rows and matches columns by position, so each SELECT must list the same columns, in the same order, with the same meaning and type. Convert units (cents to dollars) and parse text dates with their real format before stacking. Add a column that says which source each row came from.

UNION without ALL also removes duplicate rows, which costs a sort and can drop real rows; use UNION ALL unless you mean to deduplicate.

## Steps

1. Select east_sales as source 'East', order_id, sale_date and amount.
2. Select west_sales as source 'West' with the id as text, the date parsed with '%m/%d/%Y' and the amount divided by 100.
3. UNION ALL them into all_sales.

## What this run proves

- Your SQL ran on this PC with DuckDB; all_sales has every sale from both systems with aligned columns, dollar amounts and correct dates.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names. T-SQL parses dates with CONVERT or TRY_CONVERT and a style number.
- Currency conversion, which these two sources don't need.

## Microsoft Learn

- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
- [Data types in Power Query](https://learn.microsoft.com/power-query/data-types)
