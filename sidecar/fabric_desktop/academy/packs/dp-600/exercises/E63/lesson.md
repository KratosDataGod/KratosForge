# NULLs in aggregates, joins and comparisons

The customer summary disagrees with the CRM. Some customers have no email, no rating, no tier or no region, and each of those NULLs is handled differently by SQL.

## What you'll do

Write a regional customer summary that handles NULLs correctly in counts, averages, comparisons and grouping: count only real emails, average only given ratings, count customers not in Gold including those with no tier, and label a missing region.

## Background

NULL means unknown, and SQL treats it consistently once you know the rules:

- `count(*)` counts rows; `count(column)` counts non-NULL values.
- `avg(column)` ignores NULLs; replacing them with 0 first pulls the average down.
- `tier <> 'Gold'` is unknown, not true, when tier is NULL, so the row is filtered out. `tier IS DISTINCT FROM 'Gold'` treats NULL as a value.
- GROUP BY puts NULLs in one group; COALESCE gives that group a name.

## Steps

1. Group by region, labeling NULL as 'No region'.
2. Count customers, customers with an email and customers not in Gold (including no tier).
3. Average the rating over customers who gave one.

## What this run proves

- Your SQL ran on this PC with DuckDB; the summary's counts, average and comparison treat NULLs correctly.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names. T-SQL has no FILTER clause; use SUM(CASE WHEN ... THEN 1 ELSE 0 END).
- Blank versus NULL in a Power BI model, where DAX treats BLANK differently.

## Microsoft Learn

- [Using the data profiling tools](https://learn.microsoft.com/power-query/data-profiling-tools)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
