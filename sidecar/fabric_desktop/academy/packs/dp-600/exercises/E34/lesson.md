# Incremental load with a high-watermark

The orders extract only holds recent changes; older orders live only in tgt_orders. The nightly load copies the whole extract today, which overwrites good rows and loses the old ones. etl_watermark records the last modified_at that was loaded.

## What you'll do

Load only the source rows changed since the last run, update rows that already exist, insert new ones and move the watermark forward, without touching rows the source no longer sends.

## Background

A high-watermark load keeps one value per source table: the largest change time already loaded. Each run reads only rows changed after it, applies them as an upsert (update what exists, insert what doesn't) and then moves the watermark to the newest change it loaded. Rows the extract no longer carries stay in the target, because the extract is a list of changes and not the whole table.

In a Fabric Warehouse the same pattern is usually a pipeline with a Lookup for the watermark, a Copy activity with a filtered source query and a stored procedure that merges and advances the watermark. Here you write the merge and the watermark update in SQL.

## Steps

1. Read the watermark for 'orders' from etl_watermark.
2. UPDATE tgt_orders from src_orders for rows changed after the watermark.
3. INSERT the changed rows whose order_id isn't in tgt_orders yet.
4. Set the watermark to the newest modified_at you loaded, then run the final SELECT.

## What this run proves

- Your SQL ran on this PC with DuckDB; tgt_orders keeps the old orders, takes the changed and new ones once each, and the watermark moved to the newest change.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- A pipeline's Lookup and Copy activities around the load; this exercise is the SQL step only.

## Microsoft Learn

- [Incrementally load data from Data Warehouse to Lakehouse](https://learn.microsoft.com/fabric/data-factory/tutorial-incremental-copy-data-warehouse-lakehouse)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
