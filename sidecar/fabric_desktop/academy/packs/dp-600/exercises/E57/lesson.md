# Join fan-out inflates totals: find and fix it

The March sales-versus-target report says store 1 sold $500 against a target of $1,500. The store manager knows they sold $250 against $300. The query is in the starter.

## What you'll do

Find why a sales-versus-target query reports inflated totals, and fix it by joining at matching grains: aggregate sales per store first, and take only March's target.

## Background

A join multiplies rows: each sale line meets every target row of its store. If a store has two target rows, every sale counts twice; if it has three sale lines, its target counts three times. This is fan-out.

Join tables at the same grain. Aggregate sales to one row per store, pick the one target row per store you need (March), then join.

## Steps

1. Run the starter and compare it with the expected $250 and $300 for store 1.
2. Count the rows the join produces per store to see the fan-out.
3. Aggregate sales per store first, filter targets to March, then join.

## What this run proves

- Your SQL ran on this PC with DuckDB; the query returns each store's March sales and target without repeated rows.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- The same fan-out in a Power BI model, where relationships at the wrong grain cause it.

## Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
