# Running totals and year-over-year in SQL

Finance wants monthly sales with year-to-date and the change against the same month last year. February 2025 is missing from the monthly table because the store was closed.

## What you'll do

Add a year-to-date running total that restarts each year and the same month's sales a year earlier, matching on the month rather than counting rows back, so a missing month doesn't shift the comparison.

## Background

A running total is a window sum: `sum(sales) OVER (PARTITION BY year ORDER BY month)`. The PARTITION BY makes it restart each year.

For year-over-year, `lag(sales, 12)` counts twelve rows back, which is only the same month last year if no month is missing. Joining each month to the month exactly one year earlier stays right when months are missing.

## Steps

1. Compute ytd with a window sum partitioned by year and ordered by month.
2. LEFT JOIN each month to the row for month_start - INTERVAL 1 YEAR for prior_year_sales.
3. yoy_pct is the change as a percentage of the prior year, rounded to 1 decimal.

## What this run proves

- Your SQL ran on this PC with DuckDB; ytd restarts each year and the year-over-year comparison uses the same month a year earlier.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names. T-SQL writes the date shift as DATEADD(year, -1, month_start).
- DAX time intelligence (TOTALYTD, SAMEPERIODLASTYEAR), the model-side version.

## Microsoft Learn

- [SELECT - OVER clause (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/queries/select-over-clause-transact-sql)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
