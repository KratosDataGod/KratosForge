# Slowly changing dimension type 2 for customers

Sales by city must show where a customer lived when they bought, so city changes keep history. Segment is a correction field: when it changes, every version should show the new value. The load date is 1 May 2026.

## What you'll do

Load a customer dimension that keeps history for city (type 2: close the old row, add a new one) and overwrites segment (type 1), adding new customers and leaving unchanged ones alone.

## Background

A type 2 change keeps history: the current row is closed (valid_to set, is_current false) and a new row with a new surrogate key starts on the load date. Facts loaded earlier keep pointing at the old row, so past sales stay with the old city.

A type 1 change overwrites the attribute on every row of that customer, because the old value was simply wrong. One dimension often mixes both: decide per column.

## Steps

1. Overwrite segment on every row of customers whose segment changed (type 1).
2. For current rows whose city changed, set valid_to to the load date and is_current to false.
3. Insert a new current row for those customers and for new customers, with new keys and valid_from on the load date.

## Before you start

- E46

## What this run proves

- Your SQL ran on this PC with DuckDB; dim_customer keeps city history, overwrites segment, and adds new customers with their own keys.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names. A Fabric Warehouse often does this with MERGE or a pipeline's dataflow.
- Re-pointing facts at the new keys, which happens when the next facts load.

## Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
