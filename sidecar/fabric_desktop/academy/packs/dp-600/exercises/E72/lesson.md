# Subtotals with ROLLUP and GROUPING SETS

The regional report needs detail rows, a subtotal for each region and a grand total. Some sales have no category, and the old query labeled those as subtotals.

## What you'll do

Return sales by region and category with a subtotal per region and a grand total in one query, labeling subtotal rows with GROUPING() so a real NULL category isn't mistaken for a subtotal.

## Background

`GROUP BY ROLLUP (region, category)` returns the detail rows, a subtotal per region and a grand total: it's the same as `GROUPING SETS ((region, category), (region), ())`. In subtotal rows, the rolled-up column is NULL.

A real NULL value is NULL too, so COALESCE can't tell them apart. `GROUPING(category)` is 1 only on rows where category was rolled up, so use it to choose the label.

## Steps

1. GROUP BY ROLLUP (region, category) and sum the amount.
2. Label rolled-up columns with GROUPING(): 'All regions' and 'All categories'.
3. Label a real NULL category 'Uncategorized'.

## What this run proves

- Your SQL ran on this PC with DuckDB; the query returns details, region subtotals and a grand total with correct labels.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- Subtotals in a Power BI matrix visual, which the visual computes itself.

## Microsoft Learn

- [SELECT - GROUP BY (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/queries/select-group-by-transact-sql)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
