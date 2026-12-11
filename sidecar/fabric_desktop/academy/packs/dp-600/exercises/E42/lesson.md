# Derived columns: margin, age band, fiscal period

Every report recomputes margin, age band and fiscal period, and two of them disagree about July and about customers whose birthday hadn't come yet. You'll compute them once in sales_enriched.

## What you'll do

Add derived columns to a sales table: margin and margin percentage, the customer's age band on the order date, and the fiscal year and quarter for a year that starts in July.

## Background

A derived column is computed from other columns in the same row. Computing it once, in the table or view the reports read, keeps every report consistent.

Two details trip people up. Age is the number of birthdays passed, not the difference between years. And a fiscal year that starts on 1 July is named after the calendar year it ends in, so 1 July 2025 is in fiscal year 2026, quarter 1.

## Steps

1. Create sales_enriched from sales with margin = revenue - cost.
2. Add margin_pct: margin as a percentage of revenue, rounded to one decimal, empty when revenue is 0.
3. Add age_band from the age on order_date: Under 25, 25-44, 45-64 or 65+.
4. Add fiscal_year and fiscal_quarter (Q1 is July to September).

## What this run proves

- Your SQL ran on this PC with DuckDB; sales_enriched has the right margin, age band and fiscal period for every order.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names. T-SQL uses DATEDIFF and DATEPART instead of age() and date_part().
- Computed columns in a Power BI model, which this exercise doesn't build.

## Microsoft Learn

- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
- [Create date tables in Power BI Desktop](https://learn.microsoft.com/power-bi/guidance/model-date-tables)
