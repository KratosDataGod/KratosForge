# Periodic snapshot fact for inventory

The warehouse system records stock movements. Planners want stock on hand per product for every day of the first week of May, including days nothing moved.

## What you'll do

Build a daily inventory snapshot with one row per product per day, carrying the balance forward on days without movements and starting from the opening balance.

## Background

A periodic snapshot fact has one row per item per period (here, per product per day), whatever happened that day. It answers 'how much did we have' directly, which a transaction fact can only answer by adding up every movement since the start.

Build the full grid of days and products first, then compute the running balance: the opening balance plus the movements up to and including each day.

Dates here are formatted with DuckDB's `strftime`; in a Fabric Warehouse the T-SQL is `FORMAT` or `CONVERT`, and the rest of the query is the same.

## Steps

1. Make one row for each product in opening and each day from 1 to 5 May.
2. Add up each day's movements per product.
3. on_hand is the opening balance plus the running total of movements; create fact_inventory_snapshot(date_key, product_id, on_hand).

## What this run proves

- Your SQL ran on this PC with DuckDB; the snapshot has every product on every day with the right end-of-day stock.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- Snapshot retention, such as keeping daily rows for a year and monthly ones after that.

## Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [SELECT - OVER clause (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/queries/select-over-clause-transact-sql)
