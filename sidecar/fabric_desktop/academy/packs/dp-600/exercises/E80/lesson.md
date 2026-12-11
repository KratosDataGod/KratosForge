# Delta table maintenance: OPTIMIZE, VACUUM and file sizes

A clickstream job appends 30 events at a time to a lakehouse table, so after a day it holds 20 tiny files. Reports filter by customer and are getting slower. You're asked to maintain the table and show what changed.

## What you'll do

Compact a Delta table written in many small appends into few files ordered by the column queries filter on, clean up unused files without breaking time travel, and report the file counts before and after.

## Background

Every append writes at least one new Parquet file. Many small files make reads slow, because each file has a cost to open and to plan. OPTIMIZE rewrites them into fewer, larger files; with Z-order (or V-Order in Fabric) the rows are also arranged so that filters on the ordered columns can skip files.

OPTIMIZE doesn't delete the old files: older versions still point to them, so time travel keeps working. VACUUM removes files no version within the retention period needs. The default retention is 7 days; forcing it to 0 removes the files the earlier versions need, and reading those versions then fails.

In Fabric you run the same operations from a notebook or from the lakehouse's table maintenance.

## Steps

1. Leave the ingestion loop as it is: it appends 20 batches.
2. Compact the table with Z-order on customer_id, then VACUUM with the default retention.
3. Write out/maintenance.json with files_before, files_after and vacuum_removed (how many files VACUUM removed), and keep the snapshot lines.

## What this run proves

- Your script ran on this PC and left the table in one file with an OPTIMIZE in its history, all rows, a working version 0 and the right file counts.

## What it doesn't prove

- V-Order, Fabric's own write-time ordering, or the lakehouse's table maintenance page.
- Query speed: this table is far too small for the gain to show.

## Microsoft Learn

- [Delta Lake table format in Fabric](https://learn.microsoft.com/fabric/fundamentals/delta-lake-interoperability)
- [Lakehouse and Delta tables](https://learn.microsoft.com/fabric/data-engineering/lakehouse-and-delta-tables)
- [Delta Lake table optimization and V-Order](https://learn.microsoft.com/fabric/data-engineering/delta-optimization-and-v-order)
- [Lakehouse table maintenance](https://learn.microsoft.com/fabric/data-engineering/lakehouse-table-maintenance)
