# Date and fiscal calendar table

The model has no date table, so every report groups by its own date expressions and fiscal months don't line up. You'll build dim_date for fiscal year 2026 (1 July 2025 to 30 June 2026).

## What you'll do

Generate a date table for one fiscal year with a date key, calendar and fiscal attributes and a weekend flag, with exactly one row per day.

## Background

A date table has one row per day with no gaps, a key such as 20250701, and the attributes reports group by: year, month, month name, fiscal year and month, and flags such as weekend. Power BI's time intelligence needs a complete date table marked as such.

Generate the days instead of taking them from the facts, so days with no sales still exist. Watch the end of the range: a generator that includes its end date adds 1 July 2026, which belongs to the next fiscal year.

Dates here are formatted with DuckDB's `strftime`; in a Fabric Warehouse the T-SQL is `FORMAT` or `CONVERT`, and the rest of the query is the same.

## Steps

1. Generate one row per day from 1 July 2025 up to, not including, 1 July 2026.
2. Add date_key (yyyymmdd as an integer), year, month, month_name, fiscal_year and fiscal_month (July is 1).
3. Add is_weekend for Saturday and Sunday.

## What this run proves

- Your SQL ran on this PC with DuckDB; dim_date has one row per day of fiscal 2026 with the right fiscal months and weekend flags.

## What it doesn't prove

- Marking the table as a date table in a Power BI model, which happens in the model, not in SQL.
- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.

## Microsoft Learn

- [Create date tables in Power BI Desktop](https://learn.microsoft.com/power-bi/guidance/model-date-tables)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
